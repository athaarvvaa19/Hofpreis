# Hand-labelling 200 product pairs

File: `datasets/processed/handlabel_template.csv` (200 pairs). **Each of the two labellers fills their own copy, independently, without talking.** Fill the `label` column and put your name in `labeller`.

For each row decide: are the two listings the **same product**?
- `1` = same article: same brand/product, same variant (flavour, fat %, type) and same package size. Different chains selling the same branded item count as the same product.
- `0` = not the same: different brand, variant or size, or a different kind of product.
- `?` = you cannot tell from the names. These are left out of the evaluation.

Rules
- Judge only from what the row shows (names, brands, sizes, chains). Do not look the products up by barcode, and do not look at the model results; that would bias the check.
- A missing size is not a reason for `0`. If everything else says "same" and the sizes are not shown, label `1` only if the names make it very likely; otherwise `?`.
- Private-label items from different chains (e.g. a Lidl and an ALDI "Tomaten" with different brands) are `0` unless the names show they are the same item.
- Pairs are in random order and A/B sides are shuffled. The sample deliberately mixes pairs with a barcode-derived label, pairs without barcodes, pairs without REWE, and borderline cases.

After both are done (from `backend/`):
```
python -m app.ml.labelling.agreement labeller_a.csv labeller_b.csv      # kappa, label noise, disagreements
# discuss the disagreements in datasets/processed/handlabel_disagreements.csv, write resolved.csv (pair_id,label) and re-run with --resolved resolved.csv
python -m app.ml.labelling.eval_handlabel                               # precision/recall/F1 of all approaches on the hand labels
```
