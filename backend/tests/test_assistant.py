"""Shopping assistant: offline router, tool outputs, and the LLM tool-use loop with a scripted fake client (no API calls)."""
from types import SimpleNamespace as NS

import pytest

from app.assistant import agent
from app.assistant.agent import _basket_items, _strip, answer_llm, answer_offline
from app.assistant.tools import TOOLS, run_tool


# ---------------------------------------------------------------- pure functions (no database)
def test_query_stripping_removes_question_words_in_both_languages():
    assert _strip("Where is butter cheapest?") == "butter"
    assert _strip("Wo ist Nutella am günstigsten?") == "nutella"


def test_basket_parsing_reads_quantities_and_separators():
    assert _basket_items("2x butter, 3 milch, nudeln") == [dict(query="butter", quantity=2), dict(query="milch", quantity=3), dict(query="nudeln", quantity=1)]
    assert _basket_items("Was kostet mein Einkauf: Butter und Käse") == [dict(query="butter", quantity=1), dict(query="käse", quantity=1)]
    assert _basket_items("Where is butter cheapest?") is None


def test_tool_schemas_are_closed_objects():
    for t in TOOLS:
        assert t["input_schema"]["type"] == "object" and t["input_schema"]["additionalProperties"] is False
        assert t["description"]


# ---------------------------------------------------------------- tools and offline mode (database)
def test_tools_return_provenance(db, seeded):
    r = run_tool(db, "search_products", {"query": "butter"})
    assert r["total_matches"] >= 1
    hit = next(x for x in r["results"] if x["id"] == seeded["p1"])
    assert hit["price_eur"] == 2.39 and hit["price_date"] == "2026-03-01" and hit["region"] == "Bavaria" and hit["source"] == "test-source"
    p = run_tool(db, "get_product", {"product_id": seeded["p1"]})
    assert p["history_points"] == 2 and p["package"] == "250 g"


def test_tool_errors_are_returned_not_raised(db, seeded):
    assert "error" in run_tool(db, "get_product", {"product_id": 99999})
    assert "error" in run_tool(db, "no_such_tool", {})
    assert "error" in run_tool(db, "search_products", {"wrong": 1})


def test_offline_answer_ranks_by_unit_price_and_states_caveat(db, seeded):
    r = answer_offline(db, [{"role": "user", "content": "Where is butter cheapest?"}])
    assert r.mode == "offline" and r.tool_calls[0].name == "compare_prices"
    assert "REWE" in r.reply and "None are Hof shelf prices" in r.reply
    assert seeded["p1"] in r.product_ids


def test_offline_unknown_product_says_so(db, seeded):
    r = answer_offline(db, [{"role": "user", "content": "qqqzzz"}])
    assert "no listing" in r.reply.lower()


def test_chat_endpoint_offline_without_key(client, seeded, monkeypatch):
    monkeypatch.setattr(agent.settings, "anthropic_api_key", None)
    r = client.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "Where do the prices come from?"}]})
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "offline" and body["tool_calls"][0]["name"] == "dataset_info" and body["notice"]


def test_chat_endpoint_validates_input(client, seeded):
    assert client.post("/api/assistant/chat", json={"messages": []}).status_code == 422
    assert client.post("/api/assistant/chat", json={"messages": [{"role": "assistant", "content": "hi"}]}).status_code == 422


# ---------------------------------------------------------------- LLM loop with a scripted client
class FakeClient:
    """Plays back scripted responses and records each request."""

    def __init__(self, responses):
        self.responses, self.requests = list(responses), []
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})
        return self.responses.pop(0)


def _text(t):
    return NS(type="text", text=t)


def test_llm_loop_runs_tools_and_returns_grounded_answer(db, seeded):
    fake = FakeClient([
        NS(stop_reason="tool_use", content=[_text("Let me check."), NS(type="tool_use", id="tu1", name="compare_prices", input={"query": "butter"})]),
        NS(stop_reason="end_turn", content=[_text("REWE: 2.39 € (Bavaria, 2026-03-01). Not Hof prices.")]),
    ])
    r = answer_llm(db, [{"role": "user", "content": "Where is butter cheapest?"}], client=fake)
    assert r.mode == "llm" and r.reply.startswith("REWE") and [c.name for c in r.tool_calls] == ["compare_prices"]
    second = fake.requests[1]["messages"]
    assert second[1]["role"] == "assistant" and second[2]["content"][0]["type"] == "tool_result" and second[2]["content"][0]["tool_use_id"] == "tu1"
    first = fake.requests[0]
    assert first["tools"][-1]["cache_control"] == {"type": "ephemeral"} and first["output_config"]["effort"]
    assert first["fallbacks"] == "default" and "tool_choice" not in first


def test_llm_loop_marks_failed_tools_as_errors(db, seeded):
    fake = FakeClient([
        NS(stop_reason="tool_use", content=[NS(type="tool_use", id="t", name="get_product", input={"product_id": 99999})]),
        NS(stop_reason="end_turn", content=[_text("I could not find that product.")]),
    ])
    r = answer_llm(db, [{"role": "user", "content": "product 99999?"}], client=fake)
    assert fake.requests[1]["messages"][-1]["content"][0]["is_error"] is True and r.tool_calls[0].ok is False


def test_llm_refusal_is_handled(db, seeded):
    r = answer_llm(db, [{"role": "user", "content": "x"}], client=FakeClient([NS(stop_reason="refusal", content=[])]))
    assert "can't help" in r.reply


def test_api_failure_falls_back_to_offline(db, seeded, monkeypatch):
    monkeypatch.setattr(agent.settings, "anthropic_api_key", "test-key")

    def boom(*a, **k):
        raise RuntimeError("network down")
    monkeypatch.setattr(agent, "answer_llm", boom)
    r = agent.answer(db, [{"role": "user", "content": "butter"}])
    assert r.mode == "offline" and "not reachable" in r.notice
