import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import PriceSource from "../components/PriceSource";
import MatchBadge from "../components/MatchBadge";
import FlagBadges from "../components/FlagBadges";
import { basketActions } from "../basket";
import { api, euro, type MatchesResponse, type Price, type Product } from "../services/api";

// Simple dependency-free line chart. One point per dated price; different sources/regions
// are drawn as separate markers so mixed series are not silently joined into one trend.
function HistoryChart({ prices }: { prices: Price[] }) {
  const pts = prices.filter((p) => p.observation_date).map((p) => ({ t: new Date(p.observation_date!).getTime(), v: p.price, p }));
  const W = 640, H = 220, pad = { l: 48, r: 12, t: 12, b: 28 };
  const t0 = Math.min(...pts.map((p) => p.t)), t1 = Math.max(...pts.map((p) => p.t));
  const v0 = Math.min(...pts.map((p) => p.v)), v1 = Math.max(...pts.map((p) => p.v));
  const x = (t: number) => pad.l + (t1 === t0 ? (W - pad.l - pad.r) / 2 : ((t - t0) / (t1 - t0)) * (W - pad.l - pad.r));
  const y = (v: number) => pad.t + (v1 === v0 ? (H - pad.t - pad.b) / 2 : (1 - (v - v0) / (v1 - v0)) * (H - pad.t - pad.b));
  const line = pts.map((p) => `${x(p.t)},${y(p.v)}`).join(" ");
  const fmt = (t: number) => new Date(t).toLocaleDateString("en-GB", { month: "short", year: "numeric" });
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-2xl" role="img" aria-label="Price history chart">
      <line x1={pad.l} x2={W - pad.r} y1={H - pad.b} y2={H - pad.b} stroke="#d6d3d1" />
      <text x={4} y={y(v1) + 4} fontSize="11" fill="#78716c">{euro(v1)}</text>
      {v1 !== v0 && <text x={4} y={y(v0) + 4} fontSize="11" fill="#78716c">{euro(v0)}</text>}
      <text x={pad.l} y={H - 8} fontSize="11" fill="#78716c">{fmt(t0)}</text>
      {t1 !== t0 && <text x={W - pad.r} y={H - 8} fontSize="11" fill="#78716c" textAnchor="end">{fmt(t1)}</text>}
      {pts.length > 1 && <polyline points={line} fill="none" stroke="#16a34a" strokeWidth="2" />}
      {pts.map((p, i) => (
        <circle key={i} cx={x(p.t)} cy={y(p.v)} r="4" fill={p.p.is_promotion ? "#f59e0b" : "#16a34a"}>
          <title>{`${euro(p.v)} · ${p.p.observation_date} · ${p.p.region ?? "region unknown"}`}</title>
        </circle>
      ))}
    </svg>
  );
}

export default function ProductDetail() {
  const { id } = useParams();
  const [product, setProduct] = useState<Product | null>(null);
  const [history, setHistory] = useState<Price[] | null>(null);
  const [matches, setMatches] = useState<MatchesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const n = Number(id);
    if (!Number.isInteger(n)) { setError("Invalid product id"); return; }
    Promise.all([api.product(n), api.history(n)])
      .then(([p, h]) => { setProduct(p); setHistory([...h].sort((a, b) => (a.observation_date ?? "").localeCompare(b.observation_date ?? ""))); })
      .catch((e) => setError(String(e.message ?? e)));
    api.matches(n).then(setMatches).catch(() => setMatches(null));
  }, [id]);

  if (error) return <div className="mx-auto max-w-3xl px-4 py-8 text-red-700">Could not load product: {error}</div>;
  if (!product || !history) return <div className="mx-auto max-w-3xl px-4 py-8 text-stone-500">Loading…</div>;
  const lp = product.latest_price;
  return (
    <div className="mx-auto max-w-3xl px-4 py-6">
      <Link to="/" className="text-sm text-stone-500 underline">← Back to compare</Link>
      <h1 className="mt-2 text-2xl font-bold">{product.name}</h1>
      <div className="mt-1 text-sm text-stone-600">
        {product.chain}{product.brand ? ` · ${product.brand}` : ""} · {product.package ?? "package size unknown"}
      </div>
      <button onClick={() => basketActions.add({ label: product.name, product_id: product.id })} className="mt-3 rounded-lg bg-brand-500 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-600">Add to basket</button>
      {lp && (
        <div className="mt-4 rounded-xl border border-stone-200 bg-white p-4">
          <div className="text-3xl font-bold">{euro(lp.price)}</div>
          {lp.unit_price != null && <div className="text-sm text-stone-700">{euro(lp.unit_price)} per {lp.unit_price_unit === "piece" ? "piece" : lp.unit_price_unit}</div>}
          <PriceSource p={product.latest_price!} />
          <div className="mt-2"><FlagBadges flags={product.flags} /></div>
          {product.flags && <p className="mt-1 text-xs text-stone-500">{product.flags.status === "not_enough_listings" ? "Not enough comparable listings for a deal check. " : ""}{product.flags.caveat}</p>}
        </div>
      )}
      <h2 className="mt-6 text-lg font-semibold">Same product at other chains</h2>
      <p className="text-xs text-stone-500">{matches?.note ?? "Matches are model predictions, not facts."} Prices come from different dates and regions, not Hof.</p>
      {matches && matches.matches.length === 0 && <p className="mt-1 text-sm text-stone-600">No match found for this listing.</p>}
      {matches && matches.matches.length > 0 && (
        <ul className="mt-2 divide-y divide-stone-100 rounded-xl bg-white ring-1 ring-stone-200">
          {matches.matches.map((m) => (
            <li key={m.product.id} className="flex flex-wrap items-center gap-2 p-3 text-sm">
              <span className="w-24 font-medium">{m.product.chain}</span>
              <Link to={`/product/${m.product.id}`} className="flex-1 underline">{m.product.name}</Link>
              <span className="text-stone-500">{m.product.package ?? "size unknown"}</span>
              {m.product.latest_price && <span className="font-medium">{euro(m.product.latest_price.price)}</span>}
              <MatchBadge level={m.level} confidence={m.confidence} /><FlagBadges flags={m.product.flags} />
            </li>
          ))}
        </ul>
      )}
      <h2 className="mt-6 text-lg font-semibold">Price history</h2>
      {history.length <= 1 && <p className="mt-1 text-sm text-stone-600">Only one price recorded: there is no history to chart yet.</p>}
      {history.length > 0 && <div className="mt-2"><HistoryChart prices={history} /></div>}
      <table className="mt-4 w-full text-sm">
        <thead><tr className="border-b border-stone-200 text-left text-stone-500"><th className="py-1">Date</th><th>Price</th><th>Region · source</th></tr></thead>
        <tbody>
          {[...history].reverse().map((h, i) => (
            <tr key={i} className="border-b border-stone-100">
              <td className="py-1">{h.observation_date ?? "date unknown"}</td>
              <td>{euro(h.price)}{h.is_promotion && <span className="ml-1 rounded bg-amber-100 px-1 text-xs text-amber-800">Offer</span>}</td>
              <td className="text-stone-600">{h.region ?? "region unknown"} · {h.source_detail ?? h.source}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
