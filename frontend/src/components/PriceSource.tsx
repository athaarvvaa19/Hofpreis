import type { Price } from "../services/api";

// Shows where a price comes from: region, date and source, plus a promo tag.
// Every price in the UI carries this, so no number appears without provenance.
export default function PriceSource({ p }: { p: Price }) {
  const date = p.observation_date
    ? new Date(p.observation_date).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
    : "date unknown";
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs text-stone-500">
      {p.is_promotion && (
        <span className="rounded bg-amber-100 px-1.5 py-0.5 font-medium text-amber-800">Offer</span>
      )}
      <span>{p.region ?? "region unknown"}</span>
      <span aria-hidden>·</span>
      <span>{date}</span>
      <span aria-hidden>·</span>
      <span title={p.source}>{p.source_detail ?? p.source}</span>
    </div>
  );
}
