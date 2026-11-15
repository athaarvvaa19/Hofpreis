# Matching results (Sprint 2, tasks 2.3 and 2.4)

Produced by `python -m app.ml.matching.evaluate --seeds 42 43 44 45 46` and `python -m app.ml.matching.report`.
Raw per-seed values: `matching-results-seeds.json`. None of the earlier slide numbers (F1 0.84 / 0.73, 1,491 matches, ~7,700 pairs) were reused or reproduced here.

## What was compared
- **Embedding row:** the pretrained multilingual model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, downloaded from Hugging Face and used as is (cosine similarity of name embeddings, no fine-tuning). It is not an LSA stand-in.
- **TF-IDF:** character 2-4-grams, fitted on train names only.
- **Classifier:** `HistGradientBoostingClassifier` on fuzzy scores, TF-IDF cosine, embedding cosine, brand match, size ratio, number and percent tokens, category match (and price ratio in the second variant). The EAN is never a feature, and sizes come from names only.

## Protocol
- Pair set: `datasets/processed/pairs.parquet` (task 2.1). Ground truth = same valid EAN at different chains. Negatives are random cross-chain pairs and hard negatives (most similar name, different EAN).
- **There are no same-brand hard negatives**: brand exists only for REWE rows, so two cross-chain listings never both have a brand, and brands are not guessed from names.
- Each seed gives a different split by EAN (70/15/15), different negatives and a different classifier initialisation; no listing or EAN is on two sides of a split (checked in code). Test sizes: seed 42: 2390 test pairs (533 positive), seed 43: 1811 test pairs (355 positive), seed 44: 2363 test pairs (495 positive), seed 45: 2253 test pairs (466 positive), seed 46: 2262 test pairs (490 positive).
- Thresholds are tuned on val (max F1); all numbers are on test. Mean ± sample standard deviation over 5 seeds.
- Recall@1: each test query is ranked against its true partners plus the 100 TF-IDF-nearest and 100 random listings of other chains. It is a candidate pool, not the whole catalogue, so absolute values are optimistic.
- Hard-neg false-match: share of `hard_sim` negatives predicted as a match (lower is better).

## Results (test split, mean ± std over seeds 42, 43, 44, 45, 46)
| Approach | Precision | Recall | F1 | PR-AUC | Recall@1 | Hard-neg false-match |
|---|---|---|---|---|---|---|
| rules (normalised name / size + tokens) | 0.762 ± 0.049 | 0.786 ± 0.047 | 0.772 ± 0.018 | 0.820 ± 0.021 | 0.817 ± 0.023 | 0.142 ± 0.048 |
| fuzzy (rapidfuzz token_set_ratio) | 0.768 ± 0.049 | 0.816 ± 0.065 | 0.788 ± 0.028 | 0.798 ± 0.040 | 0.931 ± 0.017 | 0.143 ± 0.043 |
| TF-IDF char n-grams | 0.811 ± 0.038 | 0.825 ± 0.046 | 0.816 ± 0.013 | 0.896 ± 0.011 | 0.955 ± 0.016 | 0.112 ± 0.034 |
| pretrained multilingual embedding (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`) | 0.773 ± 0.061 | 0.673 ± 0.071 | 0.715 ± 0.022 | 0.817 ± 0.024 | 0.791 ± 0.012 | 0.116 ± 0.047 |
| **gradient-boosted classifier, no price (headline)** | 0.836 ± 0.023 | 0.826 ± 0.040 | 0.830 ± 0.024 | 0.903 ± 0.026 | 0.885 ± 0.026 | 0.093 ± 0.017 |
| gradient-boosted classifier, with price | 0.853 ± 0.031 | 0.851 ± 0.037 | 0.851 ± 0.021 | 0.921 ± 0.027 | 0.897 ± 0.021 | 0.085 ± 0.024 |

## How to read this
- **The classifier's lead is small.** Its F1 (no price: 0.830 ± 0.024) is within about one standard deviation of TF-IDF (0.816 ± 0.013). It is ahead of rules, fuzzy and embeddings on F1 (by roughly 1.5 to 5 standard deviations), and it has the lowest hard-negative false-match rate, but not by much more than the seed-to-seed spread.
- **For ranking candidates, TF-IDF is better.** Its Recall@1 (0.955) is above the classifier's (0.885); fuzzy is also above the classifier.
- **Price helps a little** (F1 0.851 vs 0.830), but prices come from different dates and regions, so the no-price model stays the headline.
- The pretrained embedding is the weakest on F1 and Recall@1. A likely reason (not tested) is that it rates near-identical product names with a different flavour, size or brand as very similar.
- **Label noise.** The EAN label is not perfect: several "false matches" below are the same product under different barcodes (e.g. other pack size or a re-coded EAN), and the crowdsourced data contains the same name recorded under several chains and a junk chain label ("Bayern"). The 200 hand-labelled pairs (task 2.5) measure this.
- **Limits.** Positives mostly involve REWE, and `brand_match` is only available for REWE rows, so the model can partly learn data-source patterns. All data comes from other regions than Hof.

## Error examples (classifier without price, seed 42)
Highest-scored wrong matches (label = different EAN):

| Chain A: name | Chain B: name | Score | Pair type | Features |
|---|---|---|---|---|
| Lidl: Zarte Filets vom Hering | Netto: Zarte Filets vom Hering | 0.996 | hard_sim | token_set 1.0, tfidf 1.0, brand_match None, size_ratio None, num_jaccard None |
| Netto: Zarte Filets vom Hering | Lidl: Appel Zarte Filets vom Hering | 0.975 | hard_sim | token_set 1.0, tfidf 0.878, brand_match None, size_ratio None, num_jaccard None |
| Netto: Erdnüsse pikant gewürzt | Lidl: Alesto Erdnüsse, pikant gewürzt | 0.970 | hard_sim | token_set 1.0, tfidf 0.879, brand_match None, size_ratio None, num_jaccard None |
| Lidl: Appel Zarte Filets vom Hering | ALDI: Appel Zarte Filets vom Hering | 0.952 | hard_sim | token_set 1.0, tfidf 1.0, brand_match None, size_ratio None, num_jaccard None |
| Lidl: Funny frisch Chipsfrisch ungarisch | REWE: Funny-frisch Chipsfrisch ungarisch 215g | 0.917 | hard_sim | token_set 1.0, tfidf 0.904, brand_match None, size_ratio None, num_jaccard 0.0 |

Lowest-scored missed matches (label = same EAN):

| Chain A: name | Chain B: name | Score | Pair type | Features |
|---|---|---|---|---|
| Kaufland: Schär PAIN CAMPAGNARD AUX GRAINES - Grandes tranches aux graines | REWE: Schär Landbrot Mehrkorn glutenfrei 250g | 0.004 | positive | token_set 0.404, tfidf 0.079, brand_match None, size_ratio None, num_jaccard 0.0 |
| Lidl: Obazda klassisch | REWE: Alpenhain Obazda 125g | 0.005 | positive | token_set 0.545, tfidf 0.242, brand_match None, size_ratio None, num_jaccard 0.0 |
| EDEKA: Cantine Caviro Tavernello White Wine 1LT | REWE: Tavernello Weißwein Tafelwein trocken 1l | 0.013 | positive | token_set 0.642, tfidf 0.354, brand_match None, size_ratio None, num_jaccard 1.0 |
| Nahkauf: Rewe Sonnenmais | REWE: ja! Super Sweet Gemüsemais 285g | 0.023 | positive | token_set 0.311, tfidf 0.161, brand_match None, size_ratio None, num_jaccard 0.0 |
| EDEKA: Langnese Capri Das Original | REWE: Langnese Capri Orangenfruchteis 9x55ml | 0.029 | positive | token_set 0.683, tfidf 0.496, brand_match None, size_ratio None, num_jaccard 0.0 |

What caused them (my reading of these examples, not a measured breakdown): the false matches are identical or near-identical generic names (same text at two chains, or the same name with and without the brand), where no feature can tell the products apart; several are probably the same product under different EANs. The missed matches are retailer-specific naming: a different language, a missing brand, or a variant name ("Langnese Capri Das Original" vs "... Orangenfruchteis 9x55ml") where token overlap is near zero and the other chain's listing has no size.
