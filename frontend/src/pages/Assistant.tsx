import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Bot, Send, Wrench } from "lucide-react";
import { chat, type ChatMessage, type ChatResponse } from "../services/api";

// Shopping assistant: answers only from the app's own data (search, compare, basket, product details).
// Each answer shows which lookups it made, so a user can check where a number came from.

interface Turn extends ChatMessage { meta?: ChatResponse }

const EXAMPLES = [
  "Where is butter cheapest?",
  "Was kostet mein Einkauf: 2x Butter, 3 Milch, Nudeln",
  "Is the Nutella at Lidl a good deal?",
  "Where do your prices come from?",
];

const TOOL_LABEL: Record<string, string> = {
  search_products: "Searched products", compare_prices: "Compared chains", get_product: "Opened product",
  compare_basket: "Priced basket", dataset_info: "Checked data sources",
};

export default function Assistant() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [turns, busy]);

  async function send(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    const history: ChatMessage[] = [...turns.map(({ role, content }) => ({ role, content })), { role: "user", content: q }];
    setTurns((t) => [...t, { role: "user", content: q }]);
    setInput(""); setBusy(true); setError(null);
    try {
      const r = await chat(history.slice(-20));
      setTurns((t) => [...t, { role: "assistant", content: r.reply, meta: r }]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col px-4 py-8">
      <h1 className="flex items-center gap-2 text-2xl font-bold"><Bot className="h-7 w-7 text-brand-500" /> Shopping assistant</h1>
      <p className="mt-2 text-sm text-stone-600">
        Ask about prices, the cheapest chain or your shopping list. Answers come only from the data in this app
        (open datasets from other regions and dates, not Hof shelf prices); every answer lists the lookups it used.
      </p>

      <div className="mt-6 space-y-4">
        {turns.length === 0 && (
          <div className="flex flex-wrap gap-2">
            {EXAMPLES.map((e) => (
              <button key={e} onClick={() => send(e)} className="rounded-full bg-white px-3 py-1.5 text-sm text-stone-700 ring-1 ring-stone-200 hover:ring-brand-500">
                {e}
              </button>
            ))}
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} className={t.role === "user" ? "flex justify-end" : ""}>
            <div className={`max-w-[90%] whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm ${t.role === "user" ? "bg-brand-500 text-white" : "bg-white ring-1 ring-stone-200"}`}>
              {t.content}
              {t.meta && (
                <div className="mt-3 border-t border-stone-100 pt-2 text-xs text-stone-500">
                  {t.meta.notice && <p className="mb-1 text-amber-700">{t.meta.notice}</p>}
                  {t.meta.tool_calls.map((c, j) => (
                    <p key={j} className="flex items-center gap-1"><Wrench className="h-3 w-3" /> {TOOL_LABEL[c.name] ?? c.name}: {c.summary}</p>
                  ))}
                  {t.meta.product_ids.length > 0 && (
                    <p className="mt-1">Products: {t.meta.product_ids.slice(0, 8).map((id) => (
                      <Link key={id} to={`/product/${id}`} className="mr-2 text-brand-600 underline">#{id}</Link>
                    ))}</p>
                  )}
                  <p className="mt-1">{t.meta.mode === "llm" ? "Answer written by an AI model from the lookups above." : "Rule-based answer (no AI model)."}</p>
                </div>
              )}
            </div>
          </div>
        ))}
        {busy && <p className="text-sm text-stone-500">Looking it up…</p>}
        {error && <p className="text-sm text-red-700">Could not get an answer: {error}</p>}
        <div ref={end} />
      </div>

      <form onSubmit={(e) => { e.preventDefault(); send(input); }} className="sticky bottom-4 mt-6 flex gap-2 rounded-2xl bg-white p-2 shadow ring-1 ring-stone-200">
        <input value={input} onChange={(e) => setInput(e.target.value)} maxLength={2000} placeholder="e.g. Where is Gouda cheapest?"
               className="flex-1 bg-transparent px-2 text-sm outline-none" aria-label="Your question" />
        <button disabled={busy || !input.trim()} className="flex items-center gap-1 rounded-xl bg-brand-500 px-3 py-2 text-sm text-white disabled:opacity-50">
          <Send className="h-4 w-4" /> Ask
        </button>
      </form>
    </div>
  );
}
