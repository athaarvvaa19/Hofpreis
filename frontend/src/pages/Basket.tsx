import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Info, Trash2 } from "lucide-react";
import { api, euro, type BasketResponse } from "../services/api";
import { basketActions, useBasket } from "../basket";
import MatchBadge from "../components/MatchBadge";
import FlagBadges from "../components/FlagBadges";

const STATUS: Record<string, string> = { missing: "Not found at this chain", size_unknown: "Size unknown: shown, not ranked", not_comparable: "Other unit: not comparable" };

export default function Basket() {
  const items = useBasket();
  const [res, setRes] = useState<BasketResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = JSON.stringify(items.map((i) => [i.id, i.quantity]));

  useEffect(() => {
    if (items.length === 0) { setRes(null); return; }
    let live = true;
    api.basket(items.map((i) => ({ query: i.query, product_id: i.product_id, product_group_id: i.product_group_id, quantity: i.quantity })))
      .then((r) => { if (live) { setRes(r); setError(null); } })
      .catch((e) => live && setError(String(e.message ?? e)));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return (
    <div className="mx-auto max-w-5xl px-4 py-6">
      <h1 className="text-2xl font-bold">Shopping basket</h1>
      <div className="mt-2 flex items-start gap-2 rounded-lg bg-brand-50 p-3 text-sm text-brand-700">
        <Info className="mt-0.5 h-4 w-4 shrink-0" />
        <span>{res?.note ?? "Add items from search or a product page. Totals only rank chains that have every item; nothing is estimated. Prices come from different dates and regions, not Hof."}</span>
      </div>
      {items.length === 0 ? (
        <p className="mt-6 text-stone-600">Your basket is empty. <Link to="/" className="underline">Search for a product</Link> and press “Add to basket”.</p>
      ) : (
        <>
          <ul className="mt-4 divide-y divide-stone-200 rounded-xl bg-white ring-1 ring-stone-200">
            {items.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-3 p-3">
                <span className="flex-1 font-medium">{i.label}</span>
                <label className="text-sm text-stone-600">Packs
                  <input type="number" min={1} max={99} value={i.quantity} onChange={(e) => basketActions.setQuantity(i.id, Number(e.target.value))}
                    className="ml-2 w-16 rounded border border-stone-300 px-2 py-1" />
                </label>
                <button onClick={() => basketActions.remove(i.id)} aria-label={`Remove ${i.label}`} className="rounded p-1.5 text-stone-500 hover:bg-stone-100"><Trash2 className="h-4 w-4" /></button>
              </li>
            ))}
          </ul>
          <button onClick={() => basketActions.clear()} className="mt-2 text-sm text-stone-500 underline">Clear basket</button>
          {error && <p className="mt-4 rounded-lg bg-red-50 p-3 text-red-700">{error}</p>}
          {res && (
            <section className="mt-6 space-y-4">
              <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900" role="note">
                <b>Prices come from different dates and regions</b> (open datasets from other parts of Germany, not Hof). The date of every price is shown on its line; totals mix prices of different ages, so compare them with care.
              </p>
              {res.lines.flatMap((l) => l.warnings.map((w, k) => <p key={`${l.index}-${k}`} className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900"><b>{l.label}:</b> {w}</p>))}
              {res.cheapest_chain
                ? <h2 className="text-lg font-semibold">Cheapest complete chain: {res.cheapest_chain}</h2>
                : <h2 className="text-lg font-semibold">No chain has every item</h2>}
              <div className="grid gap-3 md:grid-cols-2">
                {res.chains.map((c) => (
                  <div key={c.chain} className={`rounded-xl bg-white p-4 ring-1 ${c.rank === 1 ? "ring-2 ring-brand-500" : "ring-stone-200"}`}>
                    <div className="flex items-baseline justify-between">
                      <span className="font-semibold">{c.chain}</span>
                      {c.complete ? <span className="text-xs font-medium text-brand-600">{c.rank === 1 ? "Cheapest" : `Rank ${c.rank}`}</span>
                        : <span className="text-xs font-medium text-amber-700">Incomplete, not ranked</span>}
                    </div>
                    <div className="mt-1 text-2xl font-bold">{c.complete ? euro(c.total!) : <span className="text-base font-normal text-stone-500">{c.partial_total != null ? `${euro(c.partial_total)} for the items found (partial)` : "no price"}</span>}</div>
                    {c.price_dates.length === 2 && <div className="text-xs text-stone-500">Prices from {c.price_dates[0]}{c.price_dates[0] !== c.price_dates[1] ? ` to ${c.price_dates[1]}` : ""}</div>}
                    <ul className="mt-2 space-y-1 text-sm">
                      {c.lines.map((l) => (
                        <li key={l.line_index}>
                          {l.product ? (
                            <>
                              <Link to={`/product/${l.product.id}`} className="underline">{l.product.name}</Link>
                              <span className="text-stone-500"> · {l.pack ?? "size unknown"} · {l.quantity} × {euro(l.product.latest_price!.price)} = {euro(l.line_total!)}</span>
                              <span className="ml-1"><MatchBadge level={l.product.match_level} confidence={l.product.match_confidence} /> <FlagBadges flags={l.product.flags} /></span>
                              <div className="text-xs text-stone-600"><b>Price from {l.product.latest_price!.observation_date ?? "unknown date"}</b> · {l.product.latest_price!.region ?? "region unknown"}{l.status !== "ranked" ? ` · ${STATUS[l.status]}` : ""}</div>
                            </>
                          ) : <span className="text-red-700">{res.lines[l.line_index].label}: {STATUS.missing}</span>}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
