# Package-size parser: evaluation (Sprint 2, task 2.2)

Code: `backend/app/utils/units.py` (`parse_package_size`). Evaluation: `python -m app.ml.size_eval`, sample in `backend/tests/data/size_sample.csv`.

## Labelled sample
- 210 product names, sampled at random per source (seed 7): REWE 60, open-prices 70, dm 40, marktguru 40.
- **The labels were assigned by the assistant (Claude) by reading each name. They were not labelled independently or double-checked by a person.** Treat the accuracy as indicative.
- One label (`Bench Gästehandtücher 4er-Set`, 4 pieces) was corrected after seeing the parser output, so the sample is not fully blind.
- A label is the package size the name itself states (g / ml / piece); empty if the name states none (all 40 marktguru names had no label except one).

## Accuracy
| Check | Result |
|---|---|
| Original parser, 210-name sample | **207 / 210** correct (98.6%): 3 wrong values |
| Parser after fixes, same 210 names | 210 / 210. **In-sample**: the fixes were made from these failures, so this says nothing about new data |
| Fresh check, 45 parsed names from other rows (before the last fixes) | **43 / 45** correct (95.6%) |

The 3 original failures: a weight range read as the size ("(6-10 kg)"), a pack breakdown beating the stated total ("(4x2 Stück) ..., 240 g"), and a printed unit price read as the size ("500-g-Packung ... 1kg 2.98€"). The fresh check found 2 more (a "(5 Stück), 120 g" total and a "(<3 kg)" weight range); both are fixed and have tests. The fresh check was a manual read of the output, not a second labelled set, and it only covers names where the parser returned a size. A look at 40 unparsed names with digits found only count forms such as "8er-Pack" (now parsed) and lengths such as "5mx2,5cm" (deliberately not parsed).

Real-failure tests are in `backend/tests/test_units_and_text.py`. Fat percentages ("30 % Fett"), washing loads ("25 Wl") and dates ("04.26") are not read as sizes.

## Coverage (share of listings with a size)
| Source | Label parsing only | + same-EAN fill |
|---|---|---|
| dm-website | 93.0% | 93.7% |
| marktguru-offers | 0.7% (no barcodes) | 0.7% |
| open-prices | 2.0% | 29.6% |
| rewe-bavaria | 99.5% | 99.5% |

The same-EAN fill adds 1,498 sizes (24 EANs with conflicting sizes are skipped). Open Food Facts lookups come on top: see `app/data_collection/off_sizes.py`. They are rate-limited (HTTP 429), so the lookup runs slowly and resumably in the background; pair-set EANs and discounter EANs are looked up first. Sizes filled from the EAN or Open Food Facts are never used as matching features (they would leak the label).
