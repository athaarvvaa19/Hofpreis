# Matching results (Sprint 2, task 2.3)

Produced by `python -m app.ml.matching.evaluate`; raw values in `matching-results.json`.
**Single split (seed 42).** Mean ± std over 5 seeds is task 2.4 and is not in this file yet.
None of the earlier slide numbers (F1 0.84 / 0.73, 1,491 matches, ~7,700 pairs) were reused; they are not reproduced here.

## Setup
- Pairs: `datasets/processed/pairs.parquet`, built by `app/ml/pairs.py` from the same cleaning code as the importers. Ground truth = same valid EAN at different chains.
- Split by EAN (train 9093 / val 2119 / test 2390 pairs; 533 positives in test). No listing or EAN is on two sides.
- Thresholds tuned on val (max F1); all numbers below are on test.
- Recall@1: 502 test queries, each ranked against its true partners + 100 TF-IDF-nearest + 100 random listings of other chains. A candidate pool, not the whole catalogue, so absolute values are optimistic.
- Hard-neg false-match = share of `hard_sim` negatives (most similar name, different EAN) predicted as a match.
- The EAN is not a feature. Sizes used as features come from the name/grammage only (no EAN- or OFF-filled sizes).

## Results (test split, seed 42)
| Approach | Precision | Recall | F1 | PR-AUC | Recall@1 | Hard-neg false-match |
|---|---|---|---|---|---|---|
| rules | 0.762 | 0.767 | 0.764 | 0.791 | 0.859 | 0.149 |
| fuzzy (token_set_ratio) | 0.775 | 0.816 | 0.795 | 0.806 | 0.922 | 0.148 |
| TF-IDF char n-grams | 0.790 | 0.859 | 0.823 | 0.886 | 0.944 | 0.143 |
| multilingual MiniLM | 0.777 | 0.634 | 0.698 | 0.790 | 0.777 | 0.114 |
| classifier, no price (headline) | 0.840 | 0.818 | 0.829 | 0.863 | 0.910 | 0.097 |
| classifier, with price | 0.859 | 0.842 | 0.850 | 0.881 | 0.916 | 0.087 |

## Reading it honestly
- The classifier without price is the headline (prices come from different dates and regions). It beats the fuzzy baseline on F1 and halves the hard-negative false-match rate; compare the rows above for the exact values.
- TF-IDF char n-grams is a strong, simple model: highest Recall@1 and PR-AUC close to the classifier. The classifier's gain is mainly precision on hard negatives.
- The multilingual embedding is the weakest: it treats near-identical product names (different flavour/size) as very similar, and brand names/numbers carry little weight.
- Classifier runs differ slightly between runs with different feature sets; one split is not enough to rank close models. Wait for 2.4.
- Limits: positives exist mainly for REWE vs. one other chain (the data has barcodes mostly for REWE and open-prices rows); chain-pair mix differs between positives and negatives, and `brand_match` is only available for REWE rows, so the model can partly learn data-source patterns. The 200 hand-labelled pairs (2.5) are the check for this.
