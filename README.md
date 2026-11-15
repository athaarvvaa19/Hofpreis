# HofPreis

Grocery price comparison for international students in Hof: search in English or German, compare prices across supermarket chains per kilo or litre, and see where every price comes from.

**Status:** Sprint 1 prototype (search, cross-chain comparison, data import pipeline, EDA).
**Data:** open datasets from other German regions (see [Data sources](#data-sources)). Each price shows its region and date.

## Project structure

```
HofPreis/
  backend/                 FastAPI + SQLAlchemy + PostgreSQL
    app/
      main.py              API entry point
      api/routes/          products.py (search, details, history), prices.py (compare, chains, sources, stats)
      services/            product_service.py: search ranking and per-chain comparison
      database/            models.py (schema), connection.py
      data_collection/     importers for each dataset (idempotent)
      utils/               units.py (package sizes, unit prices), text.py (normalisation, EN→DE, EAN check)
      ml/                  ML pipeline (Sprint 2+)
    tests/                 pytest unit tests
  frontend/                React + TypeScript + Vite + Tailwind
  notebooks/               01_exploratory_data_analysis.ipynb
  datasets/raw/            downloaded datasets (not committed)
  documentation/           sprint plan, data-source notes, screenshots
  scripts/                 download_datasets.sh
  docker-compose.yml       local PostgreSQL
```

## Run it locally (VS Code)

Prerequisites: Python 3.11+, Node 20+, Git, and Docker Desktop (or a local PostgreSQL 15+).

**1. Database**
```bash
docker compose up -d          # starts PostgreSQL on localhost:5433 (user/pass/db: hofpreis)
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

## API (Sprint 1)

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | API and database status |
| GET | `/api/products/search?q=tomatoes&chain=Lidl` | fuzzy EN/DE product search |
| GET | `/api/products/{id}` | product details with latest price |
| GET | `/api/products/{id}/history` | all dated prices of a product |
| GET | `/api/prices/compare?q=milk` | cheapest listing per chain by unit price |
| GET | `/api/supermarkets` | chains and product counts |
| GET | `/api/sources` | data sources, licences, coverage |
| GET | `/api/stats` | dataset totals and date range |

## Data sources

| Source | Licence | Coverage |
|---|---|---|
| [german-supermarket-prices](https://github.com/loukesio/german-supermarket-prices) | ODbL 1.0 | 16 chains; Göttingen/Berlin/München regions; crowdsourced Open Prices, marktguru leaflet offers, dm website; dated 2022–2026 |
| [rewe-price-data](https://github.com/L480/rewe-price-data) `bavaria.csv` | code Apache-2.0; data from REWE's online shop | one REWE market in Bavaria; single snapshot dated by its last commit (12 Dec 2024) |

Rules applied by the importers: every price is a separate dated row; source, sub-source, region and scope are stored on each price; leaflet offers are flagged as promotions; invalid barcodes are dropped, not repaired; no date or size is guessed. The ODbL share-alike terms apply to the database built from the first source.

## Design decisions
- **Search:** product names and queries are normalised the same way (umlauts folded, so *Kase*, *Käse* and *Kaese* match), English words are expanded to German, and PostgreSQL trigram similarity ranks the results.
- **Comparison:** chains are ranked only by unit price, and only within one unit (kg, l or piece). Chains whose listings have no package size are shown but not ranked.
- **Schema:** products are stored per chain as listed; cross-chain matching lives in `product_groups`, so a wrong match never changes the raw data.

See `documentation/sprint-plan.md` for the roadmap.
