# HofPreis — sprint plan

Course timeline (two-week sprints, reviews on Mondays):

| Date | Milestone | Course task | Deliverable |
|---|---|---|---|
| Mon 2 Nov 2026 (CW45) | Sprint 1 review | Define use case / problem | Problem and users, data analysis (EDA), architecture, running prototype: import pipeline, EN/DE search, comparison |
| Mon 16 Nov 2026 (CW47) | Sprint 2 review | Analyse potential solutions / models | Labelled product-pair set; matching approaches compared (rules, fuzzy, embeddings, classifier); package sizes filled by EAN lookup; product details page with history; weekly price collection started |
| Mon 30 Nov 2026 (CW49) | Sprint 3 review | Implement solutions / models | Matching model in the app (match levels exact / variant / similar); discount and anomaly detection; shopping basket totals per chain |
| Mon 14 Dec 2026 (CW51) | Sprint 4 review | Evaluate solutions / models | Precision/recall vs baselines; error analysis; LLM shopping assistant using tool calls to the API; deployment |
| Thu 7 Jan 2027 | Final result video | Prepare presentation | Demo video of the deployed app |
| 11 / 18 Jan 2027 | Shark tank | — | 8–10 minute pitch and live demo |
| Mon 25 Jan 2027 | Code submission | — | Clean repository, README, tests, notebooks |

## ML scope, based on the Sprint 1 data analysis
1. **Product matching (main model):** decide whether two listings from different chains are the same product. Ground truth from barcodes (1,314 EANs shared across datasets) plus hand-labelled pairs. Metrics: precision, recall, F1 against a fuzzy-string baseline.
2. **Package-size and unit-price extraction:** parser evaluated on a labelled sample.
3. **Discount and anomaly detection:** z-score / percentile on unit prices within a product group; Isolation Forest as comparison.
4. **Price forecasting:** only once the weekly collection has built enough history; baseline "next price = last price" must be beaten before anything is shown to users.

## Stretch goals (after Sprint 4)
User accounts, saved shopping lists, price alerts, admin dashboard, multi-store route optimisation.

## Status (updated 11 Dec 2026)
- **Sprint 4: done.** Final evaluation vs baselines with significance tests, subgroup and error analysis, and an end-to-end pipeline test with barcodes hidden (`sprint-4-results.md`); AI shopping assistant with tool calls (`/assistant`); deployable image, Render blueprint and seed script (`deployment.md`); CI workflow. **Team decision: no hand labels**, so all evaluation uses barcode labels. **Forecasting: out of scope** (98% of series have one price).
- Still open, all outside the code: a live deployment on the team's account, a decision on showing REWE data publicly, Hof shelf prices (optional, `weekly-collection.md`), the demo video and the pitch.

## Status (15 Nov 2026, kept for history)
- **Sprint 1: done.** **Sprint 2: done** except the 200 hand labels (template ready, to be labelled by the team), the Open Food Facts lookup (running, resumable) and the Hof price source (manual weekly CSV collection by the team, `documentation/weekly-collection.md`).
- **Sprint 3: implemented** (matching in the app with levels, discount/anomaly flags, basket totals), see `documentation/sprint-3-results.md`. Open: cut-offs and group quality are not yet checked on hand labels; a first Hof price collection run is still to do.
- **Sprint 4 (not started):** evaluation vs baselines on hand labels, error analysis, LLM shopping assistant, deployment. Forecasting stays out of scope unless weekly collection builds enough history.
