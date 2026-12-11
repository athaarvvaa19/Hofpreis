# Presentation notes: Sprint 4 review, demo video, Shark Tank pitch

Drafts to adapt, not a script to read word for word. Every number comes from `sprint-4-results.md`. If a rerun changes a number, use the new value. Charts are in `screenshots/s4_*.png`.

## 1. Sprint 4 review (Mon 14 Dec), about 8 slides

**1. What Sprint 4 had to deliver.** Evaluate the models against baselines, analyse the errors, build an LLM shopping assistant with tool calls, deploy. Status: all four are done. One team decision: no hand labels, so every label comes from barcodes.

**2. Evaluation set-up.**
- Ground truth: same valid EAN at two chains means the same product.
- Splits are by EAN, so no barcode appears in train and test.
- 5 seeds, thresholds tuned on val, numbers on test.
- Two levels:
  - (a) pair classification;
  - (b) the whole grouping pipeline of the app, run with the test barcodes hidden.

**3. Pair-level results** (chart `s4_f1_by_approach.png`).

| Approach | F1 |
|---|---|
| Rules | 0.767 |
| Fuzzy | 0.785 |
| TF-IDF | 0.815 |
| Classifier | 0.829 ± 0.016 |

- Versus fuzzy: ΔF1 +0.043, 95% CI [+0.032, +0.054], McNemar p ≈ 3e-14.
- Versus TF-IDF: +0.013, CI [+0.003, +0.024]. A small but real lead.

**4. Where it fails** (subgroups + error causes).
- Pairs involving REWE are much harder (F1 0.75) than pairs between other chains (0.95). REWE names carry brand and size; crowdsourced names often don't.
- False matches are names contained in each other, e.g. "Zarte Filets vom Hering" vs "Appel Zarte Filets vom Hering".
- Missed matches are other wording or language, e.g. "Cantine Caviro Tavernello White Wine 1LT" vs "Tavernello Weißwein trocken 1l".
- Show 2 examples from the table, including one that is really barcode noise: Lidl "Alpenmilch" labelled as the same product as Ritter Sport Alpenmilch.

**5. End to end with barcodes hidden** (chart `s4_end_to_end.png`).
- The app pipeline groups 58% of the true pairs.
- Its same-article claims are right 47% of the time, against 34% for the same pipeline with fuzzy scores and 42% with TF-IDF.
- Model "exact" links are right 63% of the time, against fuzzy 44%.
- Consequence we shipped: model links now read "likely same product", and only barcode links read "same barcode".

**6. Shopping assistant** (screenshot `s4_assistant.png`, then a live demo).
- Claude calls 5 read-only tools over our own API: search, compare, product details, basket, data sources.
- It is told to state only tool results, with price date and region.
- Every answer lists its lookups.
- Without an API key a rule-based fallback answers, so the demo never depends on the network.

**7. Deployment.**
- One Docker image serves the API and frontend; plus PostgreSQL.
- The seed script fills an empty database in about 3 minutes.
- A Render blueprint and CI with tests on every push.
- Open: the REWE data licence before a public URL.

**8. Limits and next steps.**
- No Hof prices.
- Barcode labels only.
- Forecasting impossible: 98% of series have one price.
- Next: weekly Hof price collection, brand extraction for crowdsourced names, hand-checking a sample if time allows.

## 2. Demo video (due Thu 7 Jan), 3 to 4 minutes

| Time | Screen | Say |
|---|---|---|
| 0:00–0:20 | Home page | Problem: students in Hof don't know which supermarket is cheapest; prices aren't comparable across pack sizes. |
| 0:20–0:50 | Search "butter" → compare | Ranked by price per kg; each row shows date and region; size-unknown listings shown but not ranked. |
| 0:50–1:20 | Click a product → details | Price history, other chains with match level, the "possible deal (experimental)" badge and its caveat. |
| 1:20–1:50 | Basket page with 3 items | Totals per chain; incomplete chains listed with what they miss, nothing estimated. |
| 1:50–2:40 | Assistant: "Was kostet mein Einkauf: 2x Butter, 3 Milch, Nudeln" and "Where is Gouda cheapest?" | The assistant calls our API; point at the list of lookups under the answer. |
| 2:40–3:20 | Evaluation charts | Classifier vs baselines, end-to-end result, and why model matches are labelled "likely". |
| 3:20–3:40 | Data sources page | Honest about the data: open datasets, other regions, licences. |

Record from the deployed URL if it exists, otherwise locally with `docker compose -f docker-compose.prod.yml up`. If the API key is set, check one assistant answer before recording.

## 3. Shark Tank pitch (11 / 18 Jan), 8 to 10 minutes

1. **Hook (30 s).** One shopping list, two supermarkets, a real price gap per kg from our data.
2. **Problem (1 min).** Pack sizes and brands make shelf prices incomparable; no open tool covers discounters and supermarkets together; international students also face German product names.
3. **Solution (1 min).** HofPreis: English/German search, comparison per kg / litre, basket totals and an assistant that only answers from data.
4. **Live demo (3 min).** The same flow as the video, shorter. Keep the offline mode as a backup if the network fails.
5. **Technology (1.5 min).**
   - Matching model: F1 0.829 vs 0.785 for fuzzy.
   - Honest end-to-end numbers.
   - The assistant uses tool calls, not free generation.
6. **What is missing to be real (1 min).**
   - Hof shelf prices: weekly collection by volunteers or a store partnership.
   - Data licences.
   - Barcode scanning in the store.
7. **Ask / next step (30 s).** Example: a pilot with the student union, students collecting prices for one month.

## 4. Likely questions and honest answers

- **"Why no hand labels?"** A team decision on time. Barcodes give about 2,600 labelled positives across 5 seeds but contain noise, and the "similar" and "other size" levels can't be checked with them; we say so on every result.
- **"Are these Hof prices?"** No. The data comes from open datasets from other regions, 2022–2026, plus one REWE market in Bavaria from Dec 2024. The app shows date and region on every price.
- **"Can the assistant make prices up?"** It is instructed to use only tool results, and the UI shows every lookup. It is still an LLM, so the lookups are there to check against.
- **"Why not deep learning / embeddings?"** A pretrained multilingual embedding was tested in Sprint 2 and was the weakest (F1 0.709). The gradient-boosted classifier on string features is better and runs without a GPU.
- **"Forecasting?"** 98% of the price series have one observation, so there is nothing to forecast yet. Weekly collection would have to run for months first.
