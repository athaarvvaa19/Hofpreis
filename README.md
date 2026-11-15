# HofPreis

Grocery price comparison for international students in Hof: search in English or German, compare prices across supermarket chains per kilo or litre, and see where every price comes from.

**Status:** Sprint 3 (product matching with match levels, deal/anomaly flags, basket totals; Sprint 1 search and comparison; Sprint 2 pair set, size parser, matching experiments). Matches and flags are model predictions, not facts.
**Data:** open datasets from other German regions (see [Data sources](#data-sources)). Each price shows its region and date.

## Project structure

```
HofPreis/
  backend/                 FastAPI + SQLAlchemy + PostgreSQL
    app/
      main.py              API entry point
      api/routes/          products.py (search, details, history), prices.py (compare, chains, sources, stats)
      services/            product_service.py (search, comparison, matches), flags.py (deal/anomaly), basket.py
      database/            models.py (schema), connection.py
      data_collection/     importers for each dataset (idempotent)
      utils/               units.py (package sizes, unit prices), text.py (normalisation, EN→DE, EAN check)
      ml/                  pairs, size evaluation, matching/ (features, approaches, blocking, predict, build_groups), labelling/, models/
    tests/                 pytest unit tests
  frontend/                React + TypeScript + Vite + Tailwind
  notebooks/               01 EDA, 02 matching experiments, 03 Sprint 3 numbers
  datasets/raw/            downloaded datasets (not committed)
  documentation/           sprint plan, data-source notes, screenshots
  scripts/                 download_datasets.sh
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
- **Matching:** a classifier on name, size and variant features (no price, no EAN) scores candidate pairs; same valid EAN is always `exact`. A model-based link also needs a compatible product type (`ml/matching/taxonomy.py`), and "same variant, other size" needs the same first word. Cut-offs come from the validation split and are not yet checked on hand labels.
- **Flags (experimental):** deal / anomaly badges compare a unit price with comparable listings of the same group (robust median/MAD) and are only given to exact / same-variant matches; old prices are only "historical". About half of the flags in a 30-item hand check were not real deals (see `documentation/sprint-3-results.md`).
- **Basket:** nothing is estimated; a chain missing an item (or only having it with an unknown size) is incomplete and not ranked.

See `documentation/sprint-plan.md` for the roadmap.
