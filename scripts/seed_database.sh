#!/usr/bin/env bash
# Fill an empty HofPreis database: download the open datasets, import them, fill sizes, build product groups.
# Uses DATABASE_URL (or backend/.env). Safe to re-run: importers add no duplicates, groups are rebuilt.
#   bash scripts/seed_database.sh                  # both datasets
#   SEED_INCLUDE_REWE=false bash scripts/seed_database.sh   # only the ODbL dataset (e.g. for a public deployment)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RAW="$ROOT/datasets/raw"
PY="${PYTHON:-python}"
if [ "${SEED_INCLUDE_REWE:-true}" = "true" ]; then "$PY" "$ROOT/scripts/fetch_datasets.py"; else "$PY" "$ROOT/scripts/fetch_datasets.py" --no-rewe; fi
cd "$ROOT/backend"
echo "== importing german-supermarket-prices"; $PY -m app.data_collection.import_german_supermarket_prices "$RAW/german-supermarket-prices"
if [ "${SEED_INCLUDE_REWE:-true}" = "true" ]; then
  echo "== importing REWE Bavaria (snapshot dated 2024-12-12)"; $PY -m app.data_collection.import_rewe "$RAW/rewe-price-data/data/bavaria.csv" 2024-12-12
fi
echo "== filling sizes"; $PY -m app.data_collection.fill_sizes
echo "== building product groups (takes a few minutes)"; $PY -m app.ml.matching.build_groups > /dev/null
echo "== done"; $PY - <<'PY'
from sqlalchemy import text
from app.database.connection import engine
with engine.connect() as c:
    print({t: c.scalar(text(f"select count(*) from {t}")) for t in ("products", "price_observations", "product_groups")})
PY
