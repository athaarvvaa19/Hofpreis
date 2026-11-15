import type { Flags } from "../services/api";

// Deal / anomaly badges. They compare a unit price with comparable listings of the same predicted product group
// (median / MAD, last 24 months) and are never shown for old prices.
const INFO: Record<string, { label: string; cls: string; tip: string }> = {
  possible_deal: { label: "Possible deal (experimental)", cls: "bg-emerald-100 text-emerald-800", tip: "EXPERIMENTAL. Unusually low price per unit compared with comparable listings of the same predicted product group (only exact / same-variant matches are used). Not every flag is a real deal." },
  unusually_high: { label: "Unusually high (experimental)", cls: "bg-orange-100 text-orange-800", tip: "EXPERIMENTAL. Unusually high price per unit compared with comparable listings of the same predicted product group." },
  suspect_price: { label: "Check price (experimental)", cls: "bg-red-100 text-red-800", tip: "EXPERIMENTAL. Far outside the usual range; may be a size or data error." },
  historical: { label: "Historical price", cls: "bg-stone-200 text-stone-700", tip: "Not a current price (older than 90 days before the newest data), so no deal or high badge is given." },
};

export default function FlagBadges({ flags }: { flags: Flags | null | undefined }) {
  if (!flags || flags.badges.length === 0) return null;
  const stat = flags.robust_z != null
    ? ` Robust z-score ${flags.robust_z.toFixed(1)}, percentile ${flags.percentile?.toFixed(0)}, ${flags.baseline_n} comparable listings (median ${flags.baseline_median?.toFixed(2)} per ${flags.unit}).`
    : "";
  return (
    <span className="inline-flex flex-wrap gap-1">
      {flags.badges.map((b) => {
        const i = INFO[b]; if (!i) return null;
        return <span key={b} className={`rounded px-1.5 py-0.5 text-xs font-medium ${i.cls}`} title={`${i.tip}${stat} ${flags.caveat}`}>{i.label}</span>;
      })}
    </span>
  );
}
