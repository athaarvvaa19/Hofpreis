# HofPreis: project analysis and roadmap

Written Sun 15 Nov 2026, the day before the Sprint 2 review (Mon 16 Nov).

## 1. Where the project stands

| Area | State in the repo | Verified |
|---|---|---|
| Schema (chains, products, dated price observations, sources, product_groups) | Done, well designed (prices never overwritten, source/region/scope on every price) | Read |
| Importers (german-supermarket-prices, REWE) | Done, idempotent | Read; not run (needs Postgres) |
| Size parser + unit price | Done, 14 unit tests pass | `pytest` run: 14 passed |
| EN/DE search + per-chain comparison | Done (trigram search, ranks by unit price within one unit) | Read; not run |
| Frontend | Home (search/compare) and Sources pages only, 345 lines | Read |
| EDA notebook | Done, findings are sound | Read |
| `backend/app/ml/` | **Empty** (`.gitkeep`) | Read |
| Product details page / price-history UI | **Not in repo** (API endpoint exists, no page) | Read |
| Weekly collection script | **Not in repo** | Read |
| Labelled pair set, 5-approach comparison | **Not in repo** | Read |

The git history has one commit (Sprint 1).

## 2. Findings that matter

1. **Slides and repo disagree.** Slide 11 lists as "Done": the labelled pair set (1,491 matches), the 5-approach comparison, the size-parser fix with barcode fill, the details page and the weekly collection script. Slide 9 reports F1 0.84 vs 0.73 and other metrics. None of this code or data is in the uploaded repo. Either it lives on another machine or branch (then commit it), or the numbers cannot be reproduced. Reviewers can ask for the code, so this is the most urgent item.
2. **Slides contain leftover coaching text.** Slide 9 ("Why this model, in words you can use", "Your Sprint 4 error analysis can say...", "the baseline your sprint plan asks you to beat") and slide 4 ("An important distinction: ...") read like notes to you, not slide content. Slide 10 (Current Implementation) has no text; check it has the screenshots.
3. **Match ground truth is barcode-derived.** 1,314 EANs overlap between the two datasets (matches the sprint plan). That is a thin base: matches come from one chain pair (REWE vs the mixed crowdsourced set), so the model may not generalise to ALDI/Lidl names. Hand-labelling 200 pairs is the right check, and it should include cross-chain pairs without barcodes.
4. **Price as a feature is a leakage and validity risk.** Prices come from different dates and regions (REWE Bavaria Dec 2024 vs 2022-2026 crowdsourced). A classifier that gains recall from price may be learning dataset artefacts. Keep the "without price" model as the headline until it is tested on the hand-labelled set.
5. **Sizes are the real bottleneck for unit-price comparison.** In `price_history.csv`, product names contain a size for 81% of dm rows but 2% of open-prices and 0% of marktguru offers; only 76% of rows have a barcode. Barcode-based size lookup (Open Food Facts) is what unlocks discounters.
6. **No Hof data.** All prices are from other regions. The deployed app must keep saying this, and the Hof price source decision (to-do) determines whether the demo is credible.
7. **Forecasting is correctly out of scope for now** (98% of series have one price). It is only possible if weekly collection starts now: by the Shark Tank (11/18 Jan) you will have about 8 weekly points at best.
8. **Licences:** ODbL share-alike applies to the database built from dataset 1; REWE data comes from REWE's shop, so check terms before public deployment. Keep this in the final README.
9. **Test coverage is narrow:** only units/text. No tests for importers, search/compare API, or ML. REWE has 3,034 duplicate rows by (ean, name, price) that the importer drops; that logic is untested.
10. **Environment:** Open Food Facts and Hugging Face were not reachable from my sandbox, so the barcode lookup and pretrained-embedding steps must be run on your own machines.

## 3. Roadmap

### Now to Mon 16 Nov: Sprint 2 review (1 day)
Priority is making the deck and repo agree.
- [ ] Commit the matching work (pair set, 5 approaches, evaluation script/notebook) to the repo, or remove numbers you cannot reproduce from slide 9.
- [ ] Commit the details page and weekly collection script, or move them from "Done" to "To do".
- [ ] Remove the coaching text from slides 4 and 9; fill slide 10 with screenshots.
- [ ] Run the app locally end to end (`docker compose up`, importers, uvicorn, `npm run dev`) and `pytest`.
- [ ] Prepare the comparison table and 3-5 error examples (a wrong match with the feature that caused it).

### Sprint 3: Mon 16 to Mon 30 Nov: implement
- [ ] Hand-label 200 pairs (both team members label, compute agreement = label noise). Include non-barcode pairs.
- [ ] Repeat the experiment with 5 random seeds; report mean ± std, not one run.
- [ ] Run a pretrained multilingual embedding model (needs internet); replace the LSA stand-in.
- [ ] Open Food Facts size lookup by EAN; measure size coverage before/after.
- [ ] Choose a Hof price source and start weekly collection (scheduled job, dated rows, source recorded).
- [ ] Put the matching model in the app: fill `product_groups`, show match levels (exact / variant / similar).
- [ ] Discount and anomaly detection (z-score/percentile, then Isolation Forest as comparison).
- [ ] Basket totals per chain (only for products with matches in that chain; show gaps, do not guess).
- [ ] Tests: importers, compare endpoint, matching features.

### Sprint 4: Mon 30 Nov to Mon 14 Dec: evaluate and ship
- [ ] Final evaluation on the hand-labelled set: precision, recall, F1 vs fuzzy baseline, error analysis by feature.
- [ ] LLM shopping assistant using tool calls to the API (answers only from retrieved data).
- [ ] Deploy (backend + Postgres + frontend), with a demo dataset snapshot.
- [ ] Forecasting only if at least 6 weekly points exist for enough products and it beats "next = last price"; otherwise report it as future work.

### Holiday window and finals
- [ ] By 7 Jan: demo video of the deployed app.
- [ ] 11/18 Jan: 8-10 minute pitch (problem, finding that comparison needs correct matching, live demo, honest limits).
- [ ] By 25 Jan: clean repo, README, notebooks, tests, licence notes.

## 4. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Deck claims work not in the repo | Credibility at review | Section 3, first block |
| Small, barcode-biased ground truth | Overstated F1 | 200 hand-labelled pairs, 5 seeds, no-price model as headline |
| No Hof prices | Demo less convincing | Choose source this sprint; keep region labels visible |
| Too little history for forecasting | ML scope shrinks | Already scoped out; start collection immediately |
| Data licensing (ODbL, REWE shop terms) | Deployment issue | State terms; check before going public |
| Holiday gap (mid-Dec to early Jan) | Slips video | Finish deployment by 14 Dec |
