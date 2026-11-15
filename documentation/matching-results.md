# Matching results (Sprint 2, tasks 2.3 and 2.4)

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
- Each seed gives a different split by EAN (70/15/15), different negatives and a different classifier initialisation; no listing or EAN is on two sides of a split (checked in code). Test sizes: seed 42: 2363 test pairs (518 positive), seed 43: 1785 test pairs (339 positive), seed 44: 2315 test pairs (470 positive), seed 45: 2224 test pairs (450 positive), seed 46: 2261 test pairs (490 positive).
- Thresholds are tuned on val (max F1); all numbers are on test. Mean ± sample standard deviation over 5 seeds.
- Recall@1: each test query is ranked against its true partners plus the 100 TF-IDF-nearest and 100 random listings of other chains. It is a candidate pool, not the whole catalogue, so absolute values are optimistic.
- Hard-neg false-match: share of `hard_sim` negatives predicted as a match (lower is better).

## Results (test split, mean ± std over seeds 42, 43, 44, 45, 46)
| Approach | Precision | Recall | F1 | PR-AUC | Recall@1 | Hard-neg false-match |
|---|---|---|---|---|---|---|
| rules (normalised name / size + tokens) | 0.757 ± 0.055 | 0.782 ± 0.044 | 0.767 ± 0.018 | 0.815 ± 0.019 | 0.806 ± 0.025 | 0.141 ± 0.049 |
| fuzzy (rapidfuzz token_set_ratio) | 0.765 ± 0.051 | 0.811 ± 0.064 | 0.785 ± 0.027 | 0.796 ± 0.041 | 0.930 ± 0.018 | 0.141 ± 0.043 |
| TF-IDF char n-grams | 0.821 ± 0.031 | 0.812 ± 0.041 | 0.815 ± 0.014 | 0.897 ± 0.009 | 0.955 ± 0.016 | 0.099 ± 0.023 |
| pretrained multilingual embedding (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`) | 0.767 ± 0.065 | 0.667 ± 0.069 | 0.709 ± 0.022 | 0.813 ± 0.022 | 0.793 ± 0.013 | 0.116 ± 0.047 |
| **gradient-boosted classifier, no price (headline)** | 0.825 ± 0.039 | 0.826 ± 0.033 | 0.825 ± 0.020 | 0.906 ± 0.020 | 0.876 ± 0.026 | 0.098 ± 0.031 |
| gradient-boosted classifier, with price | 0.864 ± 0.042 | 0.818 ± 0.045 | 0.839 ± 0.019 | 0.920 ± 0.021 | 0.892 ± 0.022 | 0.073 ± 0.032 |

## How to read this
- **The classifier's lead is small.** Its F1 (no price: 0.825 ± 0.020) is within about one standard deviation of TF-IDF (0.815 ± 0.014). It is ahead of rules, fuzzy and embeddings on F1 (by roughly 1.5 to 5 standard deviations), and it has the lowest hard-negative false-match rate, but not by much more than the seed-to-seed spread.
- **For ranking candidates, TF-IDF is better.** Its Recall@1 (0.955) is above the classifier's (0.876); fuzzy is also above the classifier.
- **Price helps a little** (F1 0.839 vs 0.825), but prices come from different dates and regions, so the no-price model stays the headline.
- The pretrained embedding is the weakest on F1 and Recall@1. A likely reason (not tested) is that it rates near-identical product names with a different flavour, size or brand as very similar.
- **Label noise.** The EAN label is not perfect: several "false matches" below are the same product under different barcodes (e.g. other pack size or a re-coded EAN), and the crowdsourced data contains the same name recorded under several chains and a junk chain label ("Bayern"). The 200 hand-labelled pairs (task 2.5) measure this.
- **Limits.** Positives mostly involve REWE, and `brand_match` is only available for REWE rows, so the model can partly learn data-source patterns. All data comes from other regions than Hof.

## Error examples (classifier without price, seed 42)
Highest-scored wrong matches (label = different EAN):

| Chain A: name | Chain B: name | Score | Pair type | Features |
|---|---|---|---|---|
| Lidl: Zarte Filets vom Hering | Netto: Zarte Filets vom Hering | 0.998 | hard_sim | token_set 1.0, tfidf 1.0, brand_match None, size_ratio None, num_jaccard None |
| Lidl: Appel Zarte Filets vom Hering | ALDI: Appel Zarte Filets vom Hering | 0.979 | hard_sim | token_set 1.0, tfidf 1.0, brand_match None, size_ratio None, num_jaccard None |
| Netto: Zarte Filets vom Hering | Lidl: Appel Zarte Filets vom Hering | 0.978 | hard_sim | token_set 1.0, tfidf 0.88, brand_match None, size_ratio None, num_jaccard None |
| EDEKA: Erdnüsse pikant gewürzt | Lidl: Alesto Erdnüsse, pikant gewürzt | 0.971 | hard_sim | token_set 1.0, tfidf 0.883, brand_match None, size_ratio None, num_jaccard None |
| ALDI: Funny frisch Chipsfrisch ungarisch | REWE: Funny-frisch Chipsfrisch ungarisch 215g | 0.929 | hard_sim | token_set 1.0, tfidf 0.907, brand_match None, size_ratio None, num_jaccard 0.0 |

Lowest-scored missed matches (label = same EAN):

| Chain A: name | Chain B: name | Score | Pair type | Features |
|---|---|---|---|---|
| EDEKA: Obazda klassisch | REWE: Alpenhain Obazda 125g | 0.002 | positive | token_set 0.545, tfidf 0.573, brand_match None, size_ratio None, num_jaccard 0.0 |
| Kaufland: Schär PAIN CAMPAGNARD AUX GRAINES - Grandes tranches aux graines | REWE: Schär Landbrot Mehrkorn glutenfrei 250g | 0.003 | positive | token_set 0.404, tfidf 0.078, brand_match None, size_ratio None, num_jaccard 0.0 |
| EDEKA: Cantine Caviro Tavernello White Wine 1LT | REWE: Tavernello Weißwein Tafelwein trocken 1l | 0.013 | positive | token_set 0.642, tfidf 0.376, brand_match None, size_ratio None, num_jaccard 1.0 |
| Netto: Ferrero Duplo Riegel 10er-Pack | REWE: Duplo 182g, 10 Stück | 0.021 | positive | token_set 0.49, tfidf 0.386, brand_match None, size_ratio None, num_jaccard 0.5 |
| Netto: Klosterfrau Eisen+Folsäure+Vitamin C | REWE: Taxofit Direkt Eisen + Folsäure + Vitamin C 30g, 20 Portionen | 0.025 | positive | token_set 0.8, tfidf 0.487, brand_match None, size_ratio None, num_jaccard 0.0 |

What caused them (my reading of these examples, not a measured breakdown): the false matches are identical or near-identical generic names (same text at two chains, or the same name with and without the brand), where no feature can tell the products apart; several are probably the same product under different EANs. The missed matches are retailer-specific naming: a different language, a missing brand, or a variant name ("Langnese Capri Das Original" vs "... Orangenfruchteis 9x55ml") where token overlap is near zero and the other chain's listing has no size.
