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
