# Weekly price collection

Goal: build real price history. Every run stores each price as a **new dated row**; nothing is overwritten, and running the same file twice on the same day adds nothing.

## Manual collector (Hof shelf prices)
1. Copy `datasets/templates/hof_manual_prices_template.csv` to `datasets/collection/hof_prices.csv`.
2. Add one row per product seen: `chain, product, ean (optional), size (optional), price, date (YYYY-MM-DD), store`. Optional columns: `region` (default "Hof"), `promotion` (yes/no).
3. Run (from `backend/`, with the database up):
   `python -m app.data_collection.weekly_collect manual ../datasets/collection/hof_prices.csv`

Rows are rejected (and listed) if the date is missing or in the future, the price is not a positive number, or chain/product is empty. Invalid barcodes are dropped, never repaired. Sizes come from the `size` column or the product name.

Each price is stored with source `manual-hof-shelf`, scope `store`, region `Hof`, and the store name as the sub-source.

## Scheduling
Cron (every Monday 07:00, local machine with Docker running):
```
0 7 * * 1  cd /path/to/HofPreis && docker compose up -d db && docker compose --profile collect run --rm collector >> collect.log 2>&1
```
Without Docker: `0 7 * * 1  cd /path/to/HofPreis/backend && .venv/bin/python -m app.data_collection.weekly_collect manual ../datasets/collection/hof_prices.csv`

A scheduled GitHub Actions job is not included: it would need a hosted database, which is decided at deployment (Sprint 4).

## Web collectors
None yet. Which Hof price source to use (official feed, open data, manual only) is a team decision. Any retailer website needs its terms and robots.txt checked first.
