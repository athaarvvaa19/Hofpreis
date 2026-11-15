// Badge for a predicted product match. A match is a model prediction with a confidence, never a fact.
const LEVELS: Record<string, { label: string; cls: string; tip: string }> = {
  exact: { label: "Exact", cls: "bg-emerald-100 text-emerald-800",
    tip: "Same product and same size: either the same barcode (confidence 100%) or a model prediction with high confidence." },
  same_product_size_unknown: { label: "Same product, size unknown", cls: "bg-sky-100 text-sky-800",
    tip: "Model predicts the same product, but at least one size is unknown, so unit prices can’t be compared." },
  same_variant_other_size: { label: "Same variant, other size", cls: "bg-indigo-100 text-indigo-800",
    tip: "Model predicts the same product in a different package size. Compare the price per kg / l / piece." },
  similar_other_brand: { label: "Similar", cls: "bg-stone-200 text-stone-700",
    tip: "Comparable product (other brand or variant) with a medium model score. Weakest level; not used for ranking." },
};

export default function MatchBadge({ level, confidence }: { level: string | null; confidence: number | null }) {
  if (!level) return null;
  const l = LEVELS[level] ?? { label: level, cls: "bg-stone-200 text-stone-700", tip: "" };
  const pct = confidence != null ? ` ${Math.round(confidence * 100)}%` : "";
  return (
    <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-medium ${l.cls}`}
      title={`${l.tip} This is a model prediction${confidence != null ? ` with confidence ${Math.round(confidence * 100)}%` : ""}, not a verified fact.`}>
      {l.label}{pct}
    </span>
  );
}
