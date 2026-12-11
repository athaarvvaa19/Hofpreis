# HofPreis

Grocery price comparison for international students in Hof: search in English or German, compare prices across supermarket chains per kilo or litre, and see where every price comes from.

**Status:** Sprint 4 complete: evaluation against baselines with error analysis, an AI shopping assistant that answers through tool calls to the API, and a deployable Docker image. Earlier sprints: search and comparison (1), pair set, size parser and matching experiments (2), matching in the app, deal/anomaly flags and basket totals (3). Matches and flags are model predictions, not facts.
**Data:** open datasets from other German regions (see [Data sources](#data-sources)). Each price shows its region and date.

## Project structure

```
HofPreis/
  backend/                 FastAPI + SQLAlchemy + PostgreSQL
    app/
      main.py              API entry point
      api/routes/          products.py (search, details, history), prices.py (compare, chains, sources, stats), assistant.py (chat)
      assistant/           tools.py (read-only tools over the services), agent.py (Claude tool-use loop + offline fallback)
      services/            product_service.py (search, comparison, matches), flags.py (deal/anomaly), basket.py
      database/            models.py (schema), connection.py
      data_collection/     importers for each dataset (idempotent)
      utils/               units.py (package sizes, unit prices), text.py (normalisation, EN→DE, EAN check)
      ml/                  pairs, size evaluation, matching/ (features, approaches, blocking, predict, build_groups), labelling/, models/,
                           sprint4_eval.py (final evaluation)
    tests/                 pytest unit tests
  frontend/                React + TypeScript + Vite + Tailwind
  notebooks/               01 EDA, 02 matching experiments, 03 Sprint 3 numbers, 04 Sprint 4 evaluation
  datasets/raw/            downloaded datasets (not committed)
  documentation/           sprint plan, data-source notes, screenshots
  scripts/                 download_datasets.sh, fetch_datasets.py, seed_database.sh (fills an empty database)
  Dockerfile               production image: API + built frontend on one port (see documentation/deployment.md)
  docker-compose.yml       local PostgreSQL
```

## Run it locally (VS Code)

Prerequisites: Python 3.11+, Node 20+, Git, and Docker Desktop (or a local PostgreSQL 15+).

**1. Database**
```bash
docker compose up -d          # starts PostgreSQL on localhost:5433 (no Docker: any PostgreSQL 15+ on port 5433 with user/db hofpreis and the pg_trgm extension) (user/pass/db: hofpreis)
```

**2. Datasets**
```bash
bash scripts/download_datasets.sh
```

**3. Backend**
```bash
cd backend
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python -m app.data_collection.import_german_supermarket_prices ../HofPreis-datasets/german-supermarket-prices   # or ../datasets/raw/...
python -m app.data_collection.import_rewe ../HofPreis-datasets/rewe-price-data/bavaria.csv 2024-12-12        # date is mandatory: bavaria.csv last updated 12 Dec 2024
uvicorn app.main:app --reload
```
API docs: http://localhost:8000/docs. Running an importer again adds no duplicates.

**4. Frontend** (second terminal)
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173.

**5. Tests and notebook**
```bash
cd backend && python -m pytest -q
cd ../notebooks && jupyter notebook 01_exploratory_data_analysis.ipynb
```

## Matching, flags and basket jobs (Sprint 3)
Run from `backend/` after the importers:
```bash
python -m app.data_collection.fill_sizes          # fill missing sizes from same-EAN listings and the Open Food Facts cache (size_source is recorded)
python -m app.ml.matching.predict                 # (optional) retrain the persisted model; the committed one is app/ml/models/matching_clf.joblib
python -m app.ml.matching.build_groups            # clears and rebuilds product_groups, product_matches and the products' group/level/confidence (never touches names, sizes or prices)
python -m app.ml.flags_report                     # window counts, flag statistics, Isolation Forest comparison (flags themselves are computed on the fly)
python -m app.ml.sprint3_report                   # writes documentation/sprint-3-results.md
```
Match levels: `exact`, `same_product_size_unknown`, `same_variant_other_size`, `similar_other_brand` (weakest, never ranked). Flags use windows relative to the newest observation in the data (`REFERENCE_DATE` in `backend/.env` switches to today once weekly Hof collection runs): current = 90 days, baseline = 24 months, minimum 5 comparable listings. Details and measured numbers: `documentation/sprint-3-results.md`.

## Sprint 4: evaluation, assistant, deployment
```bash
cd backend
python -m app.ml.sprint4_eval        # 5-seed comparison with baselines, significance, subgroup + error analysis, end-to-end pipeline test
```
Results: `documentation/sprint-4-results.md`. Every label comes from barcodes: the team decided not to hand-label pairs, so the hand-labelling template stays in the repository unused. Headline: the classifier (no price) reaches F1 0.829 ± 0.016 against 0.785 for fuzzy matching (ΔF1 +0.043, 95% CI [+0.032, +0.054]) and 0.815 for TF-IDF (+0.013, CI [+0.003, +0.024]). With barcodes hidden, the full grouping pipeline is more precise than the same pipeline run on fuzzy or TF-IDF scores, but it misses about 4 in 10 true pairs.

**Shopping assistant** (`/assistant` page, `POST /api/assistant/chat`): Claude answers by calling the app's own read-only tools (search, compare, product details, basket, data sources) and is told to state only what the tools return, with the price date and region. Each answer lists the lookups it made. Without `ANTHROPIC_API_KEY` in `backend/.env` the assistant answers in a rule-based offline mode, so the app and the tests never need a key.

**Deployment:** `docker compose -f docker-compose.prod.yml up -d --build`, or the Render blueprint `render.yaml`; then run `scripts/seed_database.sh` once. Details and the REWE-licence caveat: `documentation/deployment.md`.

**Price forecasting** is not part of the app: 98% of the price series have one observation, so no forecast could be tested against "next price = last price". It needs weekly collection first (`documentation/weekly-collection.md`).

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | API and database status |
| GET | `/api/products/search?q=tomatoes&chain=Lidl` | fuzzy EN/DE product search |
| GET | `/api/products/{id}` | product details with latest price |
| GET | `/api/products/{id}/history` | all dated prices of a product |
| GET | `/api/products/{id}/matches` | same product at other chains: match level, confidence, latest price, flags |
| GET | `/api/prices/compare?q=milk` | cheapest listing per chain by unit price, inside the predicted product group (falls back to text search); size-unknown listings shown, not ranked |
| POST | `/api/basket/compare` | body `{"lines":[{"query"\|"product_group_id"\|"product_id", "quantity"}]}`; per-chain totals, only complete chains ranked, missing lines listed |
| GET | `/api/supermarkets` | chains and product counts |
| GET | `/api/sources` | data sources, licences, coverage |
| GET | `/api/stats` | dataset totals and date range |
| POST | `/api/assistant/chat` | body `{"messages":[{"role":"user","content":"Where is butter cheapest?"}]}`; reply, tool calls made, product ids, mode (`llm` / `offline`) |
| GET | `/api/assistant/status` | whether the assistant uses an LLM or the offline mode |

## Data sources

| Source | Licence | Coverage |
|---|---|---|
| [german-supermarket-prices](https://github.com/loukesio/german-supermarket-prices) | ODbL 1.0 | 16 chains; Göttingen/Berlin/München regions; crowdsourced Open Prices, marktguru leaflet offers, dm website; dated 2022–2026 |
| [rewe-price-data](https://github.com/L480/rewe-price-data) `bavaria.csv` | code Apache-2.0; data from REWE's online shop | one REWE market in Bavaria; single snapshot dated by its last commit (12 Dec 2024) |

Rules applied by the importers: only known retail chains are imported (other retailer labels are excluded and reported); every price is a separate dated row; source, sub-source, region and scope are stored on each price; leaflet offers are flagged as promotions; invalid barcodes are dropped, not repaired; no date or size is guessed. **Licences:** the ODbL 1.0 share-alike terms apply to the database built from the first source (including Open Food Facts sizes, © Open Food Facts contributors, ODbL). REWE's data comes from its online shop: check its terms before any public deployment. The repository code of rewe-price-data is Apache-2.0. Nothing here is a Hof price.

## Design decisions
- **Search:** product names and queries are normalised the same way (umlauts folded, so *Kase*, *Käse* and *Kaese* match), English words are expanded to German, and PostgreSQL trigram similarity ranks the results.
- **Comparison:** chains are ranked only by unit price, and only within one unit (kg, l or piece). Chains whose listings have no package size are shown but not ranked.
- **Schema:** products are stored per chain as listed; cross-chain matching lives in `product_groups` / `product_matches` (rebuilt by `build_groups`), so a wrong match never changes the raw data.
- **Matching:** a classifier on name, size and variant features (no price, no EAN) scores candidate pairs; same valid EAN is always `exact`. A model-based link also needs a compatible product type (`ml/matching/taxonomy.py`), and "same variant, other size" needs the same first word. Cut-offs come from the validation split. Without barcodes, a model "exact" link was right in about 6 of 10 cases (Sprint 4, part F), so the UI shows model links as "likely same product" and keeps "same barcode" for EAN links.
- **Flags (experimental):** deal / anomaly badges compare a unit price with comparable listings of the same group (robust median/MAD) and are only given to exact / same-variant matches; old prices are only "historical". About half of the flags in a 30-item hand check were not real deals (see `documentation/sprint-3-results.md`).
- **Basket:** nothing is estimated; a chain missing an item (or only having it with an unknown size) is incomplete and not ranked.

- **Assistant:** tool use over the existing API instead of free text generation, so every number in an answer comes from the database. A rule-based fallback keeps the feature working without a key or when the API is down.

See `documentation/sprint-plan.md` for the timeline and `documentation/presentation-notes.md` for the review / video / pitch material.
