"""Shopping assistant: Claude answers questions by calling the app's own read-only tools (app/assistant/tools.py).

Two modes
  llm      ANTHROPIC_API_KEY is set: Claude (Messages API, manual tool-use loop) decides which tools to call and writes
           the answer from the tool results only.
  offline  no key, or the API is unreachable: a small rule-based router picks one tool (basket / data question /
           price comparison) and fills a fixed answer template. Lets the app and the demo run without any LLM.

The manual loop (not the SDK tool runner) is used so every tool call can be logged and returned to the UI as a trace,
and so the database session stays under the request's control.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.assistant.tools import DATA_CAVEAT, TOOLS, run_tool
from app.core.config import settings

log = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 6

SYSTEM_PROMPT = """You are HofPreis, a grocery price assistant for shoppers in Hof (Bavaria, Germany).
You answer questions about supermarket prices, cheapest chains, shopping-list totals and the data behind them.

How to answer:
- Use the tools for every price, product or chain fact. Never state a price, product, chain or date that is not in a tool result
  from this conversation. If the tools return nothing useful, say that the data has no answer and suggest a different search.
- Prices come from open datasets from other regions and dates, not from Hof shelves. Whenever you give prices, mention the
  price date and region or source briefly, and say once that these are not Hof prices.
- Compare by price per kg / l / piece, not by shelf price, when package sizes differ. Listings with unknown size are never "cheapest".
- Matches across chains and the deal flags are model predictions: say "likely the same product" or "possible deal", not certainties.
- Prices in a basket can be from different dates; mention it when the dates differ a lot.
- Reply in the user's language (German or English). Be short: a few sentences or a compact list, euro amounts with two decimals.
- You cannot buy anything, see live store stock or know today's prices; say so if asked."""


@dataclass
class ToolCall:
    name: str
    input: dict
    ok: bool
    summary: str


@dataclass
class AssistantReply:
    reply: str
    mode: str                       # "llm" | "offline"
    tool_calls: list[ToolCall] = field(default_factory=list)
    product_ids: list[int] = field(default_factory=list)
    notice: str | None = None


def _summarise(name: str, result: dict) -> str:
    if "error" in result:
        return result["error"]
    if name == "search_products":
        return f"{result.get('total_matches', 0)} listings for '{result.get('query')}'"
    if name == "compare_prices":
        return f"{len(result.get('chains', []))} chains compared ({result.get('mode')})"
    if name == "compare_basket":
        return f"{len(result.get('items', []))} items, cheapest complete chain: {result.get('cheapest_complete_chain') or 'none'}"
    if name == "get_product":
        return f"product {result.get('id')}: {result.get('name')}"
    return "dataset overview"


def _ids(obj) -> list[int]:
    """Product ids found in a tool result (for links in the UI)."""
    out: list[int] = []
    if isinstance(obj, dict):
        if isinstance(obj.get("id"), int) and "chain" in obj:
            out.append(obj["id"])
        for v in obj.values():
            out += _ids(v)
    elif isinstance(obj, list):
        for v in obj:
            out += _ids(v)
    return out


def _call(db: Session, name: str, args: dict, trace: list[ToolCall], ids: list[int]) -> dict:
    result = run_tool(db, name, args)
    trace.append(ToolCall(name=name, input=args, ok="error" not in result, summary=_summarise(name, result)))
    ids += [i for i in _ids(result) if i not in ids]
    return result


# ------------------------------------------------------------------------------------------------ LLM mode
def _client():
    import anthropic  # imported lazily: the app runs without the package in offline mode
    return anthropic.Anthropic(api_key=settings.anthropic_api_key, max_retries=2, timeout=90.0)


def answer_llm(db: Session, messages: list[dict], client=None) -> AssistantReply:
    client = client or _client()
    tools = [dict(t) for t in TOOLS]
    tools[-1]["cache_control"] = {"type": "ephemeral"}          # caches tools + system (stable prefix)
    convo: list[dict] = [{"role": m["role"], "content": m["content"]} for m in messages]
    trace: list[ToolCall] = []
    ids: list[int] = []
    for _ in range(MAX_TOOL_ROUNDS + 1):
        resp = client.beta.messages.create(
            model=settings.assistant_model, max_tokens=16000,
            system=[{"type": "text", "text": SYSTEM_PROMPT}], tools=tools, messages=convo,
            output_config={"effort": settings.assistant_effort},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",   # a declined request is retried on a fallback model
        )
        if resp.stop_reason == "refusal":
            return AssistantReply("I can't help with that request. I can compare grocery prices and shopping lists.", "llm", trace, ids)
        tool_uses = [b for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason != "tool_use" or not tool_uses:
            text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
            if resp.stop_reason == "max_tokens":
                text += "\n\n(The answer was cut off.)"
            return AssistantReply(text or "I could not find an answer in the data.", "llm", trace, ids)
        convo.append({"role": "assistant", "content": resp.content})   # full content, unchanged (thinking blocks included)
        results = []
        for tu in tool_uses:
            args = tu.input if isinstance(tu.input, dict) else {}
            r = _call(db, tu.name, args, trace, ids)
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": json.dumps(r, default=str, ensure_ascii=False),
                            **({"is_error": True} if "error" in r else {})})
        convo.append({"role": "user", "content": results})            # all results of one turn in one message
    return AssistantReply("I needed too many steps for this question. Please ask something more specific.", "llm", trace, ids)


# ------------------------------------------------------------------------------------------------ offline mode
_DATA_Q = re.compile(r"\b(where .*(data|prices?) come|source|sources|daten|quelle|licen[cs]e|lizenz|coverage|how many products|wie viele produkte)\b", re.I)
_BASKET_HINT = re.compile(r"\b(basket|shopping list|list|einkaufs(liste|korb)|warenkorb)\b", re.I)
_FILLER = re.compile(r"\b(where|is|are|the|a|an|cheapest|cheaper|cheap|price|prices|of|for|buy|can|i|get|find|what|does|cost|costs|how|much|"
                     r"wo|ist|sind|der|die|das|am|günstigste[nrs]?|gunstigste[nrs]?|billigste[nrs]?|preis|preise|von|für|fur|kaufen|kann|ich|"
                     r"was|kostet|wie|viel|please|bitte|my|mein|meine|compare|vergleiche?|in|hof|at|bei|show|me|zeig|mir)\b", re.I)
_QTY = re.compile(r"^\s*(\d{1,2})\s*(?:x|×|mal)?\s+(.+)$", re.I)


def _strip(text: str) -> str:
    t = _FILLER.sub(" ", text.lower())
    t = re.sub(r"[?!.:;\"]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _basket_items(text: str) -> list[dict] | None:
    body = re.sub(r"^.*?:", "", text) if ":" in text else text
    parts = [p.strip() for p in re.split(r",|\n|;|\bund\b|\band\b|\+", body) if p.strip()]
    if len(parts) < 2 and not _BASKET_HINT.search(text):
        return None
    items = []
    for p in parts:
        m = _QTY.match(p)
        q, n = (m.group(2), int(m.group(1))) if m else (p, 1)
        q = _strip(re.sub(r"\b(basket|shopping list|einkaufsliste|warenkorb)\b", " ", q, flags=re.I))
        if q:
            items.append(dict(query=q, quantity=n))
    return items if len(items) >= 1 and (len(items) >= 2 or _BASKET_HINT.search(text)) else None


def _eur(x) -> str:
    return "–" if x is None else f"{x:.2f} €"


def answer_offline(db: Session, messages: list[dict], notice: str | None = None) -> AssistantReply:
    text = messages[-1]["content"]
    trace: list[ToolCall] = []; ids: list[int] = []
    if _DATA_Q.search(text):
        r = _call(db, "dataset_info", {}, trace, ids)
        top = ", ".join(f"{k} ({v:,})" for k, v in list(r["chains"].items())[:6])
        reply = (f"The app holds {r['products']:,} product listings with {r['prices']:,} prices ({r['oldest_price']} to {r['newest_price']}). "
                 f"Largest chains: {top}. Sources: " + "; ".join(f"{s['name']} ({s['licence'] or 'licence n/a'})" for s in r["sources"]) + f". {DATA_CAVEAT}")
        return AssistantReply(reply, "offline", trace, ids, notice)
    items = _basket_items(text)
    if items:
        r = _call(db, "compare_basket", {"items": items}, trace, ids)
        if "error" in r:
            return AssistantReply(r["error"], "offline", trace, ids, notice)
        lines = [f"Shopping list: " + ", ".join(f"{i['quantity']}× {i['query']}" for i in items) + "."]
        complete = [c for c in r["chains"] if c["complete"]]
        if complete:
            for c in complete[:3]:
                lines.append(f"- {c['chain']}: {_eur(c['total_eur'])} (prices from {' to '.join(c['price_dates']) or 'n/a'})")
            lines.append(f"Cheapest complete basket: {r['cheapest_complete_chain']}.")
        else:
            lines.append("No chain has every item with a known size, so no total is ranked.")
        part = [c for c in r["chains"] if not c["complete"]][:3]
        if part:
            lines.append("Incomplete: " + "; ".join(f"{c['chain']} misses {', '.join(c['missing'] + c['size_unknown']) or 'a comparable size'}" for c in part) + ".")
        lines.append(DATA_CAVEAT)
        return AssistantReply("\n".join(lines), "offline", trace, ids, notice)
    q = _strip(text) or text.strip()
    r = _call(db, "compare_prices", {"query": q[:100]}, trace, ids)
    ranked = [c for c in r["chains"] if c["ranked"] and c.get("cheapest")]
    if not r["chains"]:
        return AssistantReply(f"I found no listing for “{q}”. Try a German word (e.g. Milch, Käse, Nudeln) or a brand name.", "offline", trace, ids, notice)
    out = [f"“{q}”" + (f" (product group: {r['group']})" if r.get("group") else "") + ":"]
    for c in (ranked or r["chains"])[:5]:
        p = c["cheapest"]
        unit = f", {p['unit_price']:.2f} €/{p['unit']}" if p.get("unit_price") else ""
        out.append(f"- {c['chain']}: {p['name']} ({p['package']}) {_eur(p.get('price_eur'))}{unit} · {p.get('price_date') or 'date n/a'}, {p.get('region') or p.get('source')}")
    unranked = [c["chain"] for c in r["chains"] if not c["ranked"]]
    if ranked and unranked:
        out.append(f"Also listed without a known package size (not ranked): {', '.join(unranked[:6])}.")
    if ranked:
        out.append(f"Cheapest by unit price: {ranked[0]['chain']}.")
    else:
        out.append("No package sizes are known here, so the chains are not ranked.")
    out.append(DATA_CAVEAT)
    return AssistantReply("\n".join(out), "offline", trace, ids, notice)


# ------------------------------------------------------------------------------------------------ entry point
def answer(db: Session, messages: list[dict]) -> AssistantReply:
    if not settings.anthropic_api_key:
        return answer_offline(db, messages, notice="Offline mode: no LLM key is configured, so a simple rule-based answer is shown.")
    try:
        return answer_llm(db, messages)
    except Exception as e:  # noqa: BLE001  - any API / network failure falls back to the offline answer
        log.warning("assistant LLM call failed: %s: %s", type(e).__name__, e)
        return answer_offline(db, messages, notice=f"The language model was not reachable ({type(e).__name__}); showing a rule-based answer.")
