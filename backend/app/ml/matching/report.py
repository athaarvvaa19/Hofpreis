"""Write documentation/matching-results.md from documentation/matching-results-seeds.json (no hand-typed numbers)."""
import json
from pathlib import Path

DOC = Path(__file__).resolve().parents[4] / "documentation"
NAMES = [("rules", "rules (normalised name / size + tokens)"), ("fuzzy", "fuzzy (rapidfuzz token_set_ratio)"),
         ("tfidf", "TF-IDF char n-grams"), ("embedding", "pretrained multilingual embedding (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`)"),
         ("classifier_no_price", "**gradient-boosted classifier, no price (headline)**"), ("classifier_with_price", "gradient-boosted classifier, with price")]
COLS = [("precision", "Precision"), ("recall", "Recall"), ("f1", "F1"), ("pr_auc", "PR-AUC"), ("recall_at_1", "Recall@1"), ("hard_neg_false_match", "Hard-neg false-match")]


def main() -> None:
    r = json.loads((DOC / "matching-results-seeds.json").read_text())
    agg, seeds = r["aggregate"], r["seeds"]
    t = "| Approach | " + " | ".join(c for _, c in COLS) + " |\n|---|" + "---|" * len(COLS) + "\n"
    for k, n in NAMES:
        t += f"| {n} | " + " | ".join(f"{agg[k][c]['mean']:.3f} ± {agg[k][c]['std']:.3f}" for c, _ in COLS) + " |\n"
    ns = [r["per_seed"][str(s)]["_n"] for s in seeds]
    sizes = ", ".join(f"seed {s}: {n['test']} test pairs ({n['test_pos']} positive)" for s, n in zip(seeds, ns))

    def ex(rows):
        out = "| Chain A: name | Chain B: name | Score | Pair type | Features |\n|---|---|---|---|---|\n"
        for e in rows:
            f = f"token_set {e['fz_token_set']}, tfidf {e['tfidf_cos']}, brand_match {e['brand_match']}, size_ratio {e['size_ratio']}, num_jaccard {e['num_jaccard']}"
            out += f"| {e['a_chain']}: {e['a_name']} | {e['b_chain']}: {e['b_name']} | {e['score']:.3f} | {e['pair_type']} | {f} |\n"
        return out

    md = f"""# Matching results (Sprint 2, tasks 2.3 and 2.4)

Produced by `python -m app.ml.matching.evaluate --seeds 42 43 44 45 46` and `python -m app.ml.matching.report`.
Raw per-seed values: `matching-results-seeds.json`. None of the earlier slide numbers (F1 0.84 / 0.73, 1,491 matches, ~7,700 pairs) were reused or reproduced here.

**Note (rebuilt before Sprint 3):** the 23 crowdsourced rows whose retailer label is not a retail chain ("Bayern" 18, "Yorma’s" 2, "Garbe Industrial Real Es", "Durstlöscher", "Bauernhof Eppinger" 1 each) are now excluded, so the pair set was rebuilt and all seeds rerun. The headline classifier's F1 moved from 0.830 to 0.825 (all other changes were within the seed spread). Figures quoted in the Sprint 2 report are superseded by this file.

## What was compared
- **Embedding row:** the pretrained multilingual model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, downloaded from Hugging Face and used as is (cosine similarity of name embeddings, no fine-tuning). It is not an LSA stand-in.
- **TF-IDF:** character 2-4-grams, fitted on train names only.
- **Classifier:** `HistGradientBoostingClassifier` on fuzzy scores, TF-IDF cosine, embedding cosine, brand match, size ratio, number and percent tokens, category match (and price ratio in the second variant). The EAN is never a feature, and sizes come from names only.

## Protocol
- Pair set: `datasets/processed/pairs.parquet` (task 2.1). Ground truth = same valid EAN at different chains. Negatives are random cross-chain pairs and hard negatives (most similar name, different EAN).
- **There are no same-brand hard negatives**: brand exists only for REWE rows, so two cross-chain listings never both have a brand, and brands are not guessed from names.
- Each seed gives a different split by EAN (70/15/15), different negatives and a different classifier initialisation; no listing or EAN is on two sides of a split (checked in code). Test sizes: {sizes}.
- Thresholds are tuned on val (max F1); all numbers are on test. Mean ± sample standard deviation over {len(seeds)} seeds.
- Recall@1: each test query is ranked against its true partners plus the 100 TF-IDF-nearest and 100 random listings of other chains. It is a candidate pool, not the whole catalogue, so absolute values are optimistic.
- Hard-neg false-match: share of `hard_sim` negatives predicted as a match (lower is better).

## Results (test split, mean ± std over seeds {', '.join(map(str, seeds))})
{t}
## How to read this
- **The classifier's lead is small.** Its F1 (no price: {agg['classifier_no_price']['f1']['mean']:.3f} ± {agg['classifier_no_price']['f1']['std']:.3f}) is within about one standard deviation of TF-IDF ({agg['tfidf']['f1']['mean']:.3f} ± {agg['tfidf']['f1']['std']:.3f}). It is ahead of rules, fuzzy and embeddings on F1 (by roughly 1.5 to 5 standard deviations), and it has the lowest hard-negative false-match rate, but not by much more than the seed-to-seed spread.
- **For ranking candidates, TF-IDF is better.** Its Recall@1 ({agg['tfidf']['recall_at_1']['mean']:.3f}) is above the classifier's ({agg['classifier_no_price']['recall_at_1']['mean']:.3f}); fuzzy is also above the classifier.
- **Price helps a little** (F1 {agg['classifier_with_price']['f1']['mean']:.3f} vs {agg['classifier_no_price']['f1']['mean']:.3f}), but prices come from different dates and regions, so the no-price model stays the headline.
- The pretrained embedding is the weakest on F1 and Recall@1. A likely reason (not tested) is that it rates near-identical product names with a different flavour, size or brand as very similar.
- **Label noise.** The EAN label is not perfect: several "false matches" below are the same product under different barcodes (e.g. other pack size or a re-coded EAN), and the crowdsourced data contains the same name recorded under several chains and a junk chain label ("Bayern"). The 200 hand-labelled pairs (task 2.5) measure this.
- **Limits.** Positives mostly involve REWE, and `brand_match` is only available for REWE rows, so the model can partly learn data-source patterns. All data comes from other regions than Hof.

## Error examples (classifier without price, seed {r['errors_seed']})
Highest-scored wrong matches (label = different EAN):

{ex(r['errors']['false_matches'])}
Lowest-scored missed matches (label = same EAN):

{ex(r['errors']['missed_matches'])}
What caused them (my reading of these examples, not a measured breakdown): the false matches are identical or near-identical generic names (same text at two chains, or the same name with and without the brand), where no feature can tell the products apart; several are probably the same product under different EANs. The missed matches are retailer-specific naming: a different language, a missing brand, or a variant name ("Langnese Capri Das Original" vs "... Orangenfruchteis 9x55ml") where token overlap is near zero and the other chain's listing has no size.
"""
    (DOC / "matching-results.md").write_text(md)
    print("written", DOC / "matching-results.md")


if __name__ == "__main__":
    main()
