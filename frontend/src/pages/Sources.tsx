import { useEffect, useState } from "react";
import { api, type Source } from "../services/api";

// Data transparency page: every source, its licence and what it actually covers.
export default function Sources() {
  const [sources, setSources] = useState<Source[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.sources().then(setSources).catch((e) => setError(e.message)); }, []);

  return (
    <div className="mx-auto max-w-4xl px-4 py-10">
      <h1 className="text-2xl font-bold">Data sources</h1>
      <p className="mt-2 text-stone-600">
        Every price in HofPreis links back to one of these sources. Coverage notes say where the prices were observed.
      </p>
      {error && <p className="mt-6 text-red-700">Could not load sources: {error}</p>}
      {!sources && !error && <p className="mt-6 text-stone-500">Loading…</p>}
      <div className="mt-6 space-y-4">
        {sources?.map((s) => (
          <div key={s.name} className="rounded-xl bg-white p-5 ring-1 ring-stone-200">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="font-semibold">{s.name}</h2>
              <span className="text-sm text-stone-500">{s.price_count.toLocaleString("en")} prices</span>
            </div>
            {s.coverage_note && <p className="mt-2 text-sm text-stone-700">{s.coverage_note}</p>}
            <dl className="mt-3 grid gap-1 text-sm text-stone-500 sm:grid-cols-[8rem_1fr]">
              <dt>Licence</dt><dd>{s.licence ?? "unknown"}</dd>
              <dt>Last import</dt><dd>{s.last_successful_import?.slice(0, 16).replace("T", " ") ?? "never"}</dd>
              {s.url && (<><dt>Link</dt><dd><a href={s.url} className="text-brand-600 underline" target="_blank" rel="noreferrer">{s.url}</a></dd></>)}
            </dl>
          </div>
        ))}
      </div>
    </div>
  );
}
