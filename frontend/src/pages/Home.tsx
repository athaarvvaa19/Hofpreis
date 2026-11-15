import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Search, Info, LayoutGrid, List } from "lucide-react";
import { api, euro, unitLabel, type CompareResponse, type SearchResponse, type Stats } from "../services/api";
import PriceSource from "../components/PriceSource";
import MatchBadge from "../components/MatchBadge";
import FlagBadges from "../components/FlagBadges";
import { basketActions } from "../basket";

const SUGGESTIONS = ["Tomatoes", "Milch", "Basmati rice", "Eggs", "Butter", "Bananas", "Käse", "Bread"];

export default function Home() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [input, setInput] = useState(q);
  const [search, setSearch] = useState<SearchResponse | null>(null);
  const [compare, setCompare] = useState<CompareResponse | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [grid, setGrid] = useState(false);

  useEffect(() => { api.stats().then(setStats).catch(() => setStats(null)); }, []);

  useEffect(() => {
    setInput(q);
    if (!q) { setSearch(null); setCompare(null); return; }
    setLoading(true);
    setError(null);
    Promise.all([api.search(q), api.compare(q)])
      .then(([s, c]) => { setSearch(s); setCompare(c); })
      .catch((e) => setError(`Could not reach the HofPreis API (${e.message}). Is the backend running?`))
      .finally(() => setLoading(false));
  }, [q]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (input.trim()) setParams({ q: input.trim() });
  };

  const ranked = compare?.chains.filter((c) => c.cheapest_unit_price !== null) ?? [];
  const unranked = compare?.chains.filter((c) => c.cheapest_unit_price === null) ?? [];

  return (
    <div>
      <section className={`px-4 ${q ? "pt-8 pb-6" : "pt-20 pb-16"} transition-all`}>
        <div className="mx-auto max-w-3xl text-center">
          {!q && (
            <>
              <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">
                Compare grocery prices.<br />Shop smarter.
              </h1>
              <p className="mx-auto mt-4 max-w-xl text-lg text-stone-600">
                Search in English or German and see prices across German supermarkets, compared per kilo or litre.
              </p>
            </>
          )}
          <form onSubmit={submit} className="mt-8 flex gap-2 rounded-2xl bg-white p-2 shadow-sm ring-1 ring-stone-200 focus-within:ring-2 focus-within:ring-brand-500">
            <Search className="my-auto ml-2 h-5 w-5 text-stone-400" />
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Try “tomatoes”, “Milch” or “organic milk”"
              className="min-w-0 flex-1 bg-transparent px-2 py-2 text-lg outline-none"
              aria-label="Search groceries"
            />
            <button className="rounded-xl bg-brand-500 px-5 py-2 font-medium text-white hover:bg-brand-600">Search</button>
          </form>
          {!q && (
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {SUGGESTIONS.map((s) => (
                <button key={s} onClick={() => setParams({ q: s })}
                  className="rounded-full bg-white px-3 py-1 text-sm text-stone-700 ring-1 ring-stone-200 hover:bg-brand-50">
                  {s}
                </button>
              ))}
            </div>
          )}
          {!q && stats && (
            <p className="mt-10 text-sm text-stone-500">
              {stats.products.toLocaleString("en")} products · {stats.price_observations.toLocaleString("en")} prices ·{" "}
              {stats.chains} chains · data from {stats.oldest_observation?.slice(0, 4)}–{stats.newest_observation?.slice(0, 4)}
            </p>
          )}
        </div>
      </section>

      {loading && <p className="text-center text-stone-500">Searching…</p>}
      {error && <p className="mx-auto max-w-3xl rounded-lg bg-red-50 p-4 text-red-700">{error}</p>}

      {search && compare && !loading && (
        <div className="mx-auto max-w-6xl space-y-10 px-4 pb-20">
          <div className="flex items-start gap-2 rounded-lg bg-brand-50 p-3 text-sm text-brand-700">
            <Info className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{compare.note} Searched for: {search.expanded_terms.join(", ")}.</span>
          </div>

          <section>
            <h2 className="mb-3 text-lg font-semibold">Cheapest per chain (by unit price)</h2>
            {ranked.length === 0 ? (
              <p className="text-stone-500">No listing with a known package size matched, so prices can’t be compared fairly.</p>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {ranked.map((c, i) => c.cheapest?.latest_price && (
                  <div key={c.chain} className={`rounded-xl bg-white p-4 ring-1 ${i === 0 ? "ring-2 ring-brand-500" : "ring-stone-200"}`}>
                    <div className="flex items-baseline justify-between">
                      <span className="font-semibold">{c.chain}</span>
                      {i === 0 && <span className="text-xs font-medium text-brand-600">Lowest</span>}
                    </div>
                    <div className="mt-2 text-2xl font-bold">
                      {euro(c.cheapest_unit_price!)}<span className="text-base font-normal text-stone-500"> / {unitLabel(c.unit)}</span>
                    </div>
                    <div className="mt-1 text-sm text-stone-700"><Link to={`/product/${c.cheapest.id}`} className="underline">{c.cheapest.name}</Link> · {euro(c.cheapest.latest_price.price)}</div>
                    <div className="mt-1 flex flex-wrap gap-1"><MatchBadge level={c.cheapest.match_level} confidence={c.cheapest.match_confidence} /><FlagBadges flags={c.cheapest.flags} /></div>
                    <div className="mt-2"><PriceSource p={c.cheapest.latest_price} /></div>
                    <div className="mt-1 text-xs text-stone-400">{c.matches} matching listings</div>
                    <button onClick={() => basketActions.add({ label: c.cheapest!.name, product_id: c.cheapest!.id })} className="mt-2 rounded border border-stone-300 px-2 py-1 text-xs hover:bg-stone-50">Add to basket</button>
                  </div>
                ))}
              </div>
            )}
            <button onClick={() => basketActions.add({ label: search.query, query: search.query })} className="mt-3 rounded-lg bg-brand-500 px-3 py-1.5 text-sm font-medium text-white hover:bg-brand-600">Add “{search.query}” to basket</button>
            {compare.mode === "group" && compare.group && (
              <p className="mt-3 text-sm text-stone-600">
                Compared within a predicted product group: “{compare.group.name}” ({compare.group.members} listings).
                Matches are model predictions, not facts.
              </p>
            )}
            {compare.chains.some((c) => c.size_unknown.length > 0) && (
              <div className="mt-3 rounded-lg bg-stone-100 p-3 text-sm text-stone-700">
                <div className="font-medium">Size unknown (shown, not ranked, no price per kg/l estimated)</div>
                <ul className="mt-1 list-disc pl-5">
                  {compare.chains.flatMap((c) => c.size_unknown.map((p) => (
                    <li key={p.id}>{c.chain}: <Link to={`/product/${p.id}`} className="underline">{p.name}</Link>
                      {p.latest_price ? ` · ${euro(p.latest_price.price)}` : ""} <MatchBadge level={p.match_level} confidence={p.match_confidence} />
                    </li>
                  )))}
                </ul>
              </div>
            )}
            {compare.similar.length > 0 && (
              <div className="mt-3 rounded-lg bg-stone-50 p-3 text-sm text-stone-700 ring-1 ring-stone-200">
                <div className="font-medium">Similar products (weaker match, not ranked)</div>
                <ul className="mt-1 list-disc pl-5">
                  {compare.similar.map((p) => (
                    <li key={p.id}>{p.chain}: <Link to={`/product/${p.id}`} className="underline">{p.name}</Link>
                      {p.latest_price ? ` · ${euro(p.latest_price.price)}` : ""} <MatchBadge level={p.match_level} confidence={p.match_confidence} /></li>
                  ))}
                </ul>
              </div>
            )}
            {unranked.length > 0 && (
              <p className="mt-3 text-sm text-stone-500">
                Also found at {unranked.map((c) => c.chain).join(", ")}, but without package sizes, so not ranked.
              </p>
            )}
          </section>

          <section>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-lg font-semibold">{search.total.toLocaleString("en")} matching products</h2>
              <div className="flex gap-1">
                <button onClick={() => setGrid(false)} aria-label="List view" className={`rounded p-1.5 ${!grid ? "bg-stone-200" : ""}`}><List className="h-4 w-4" /></button>
                <button onClick={() => setGrid(true)} aria-label="Grid view" className={`rounded p-1.5 ${grid ? "bg-stone-200" : ""}`}><LayoutGrid className="h-4 w-4" /></button>
              </div>
            </div>
            <div className={grid ? "grid gap-3 sm:grid-cols-2 lg:grid-cols-4" : "divide-y divide-stone-200 rounded-xl bg-white ring-1 ring-stone-200"}>
              {search.results.map((p) => (
                <div key={p.id} className={grid ? "rounded-xl bg-white p-3 ring-1 ring-stone-200" : "flex flex-col gap-1 p-3 sm:flex-row sm:items-center sm:gap-4"}>
                  {p.image_url && <img src={p.image_url} alt="" loading="lazy" className={grid ? "mb-2 h-28 w-full object-contain" : "hidden h-12 w-12 object-contain sm:block"} />}
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium"><Link to={`/product/${p.id}`} className="hover:underline">{p.name}</Link></div>
                    <div className="text-sm text-stone-500">{p.chain}{p.package ? ` · ${p.package}` : ""}{p.category ? ` · ${p.category}` : ""}</div>
                    {p.latest_price && <PriceSource p={p.latest_price} />}
                  </div>
                  {p.latest_price && (
                    <div className={grid ? "mt-2" : "text-right"}>
                      <div className="font-semibold">{euro(p.latest_price.price)}</div>
                      {p.latest_price.unit_price !== null && (
                        <div className="text-xs text-stone-500">{euro(p.latest_price.unit_price)} / {unitLabel(p.latest_price.unit_price_unit)}</div>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
