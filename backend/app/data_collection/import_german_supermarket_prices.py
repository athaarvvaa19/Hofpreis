"""Import the loukesio/german-supermarket-prices dataset (ODbL 1.0).

Source: https://github.com/loukesio/german-supermarket-prices
Files used: data/prices.csv (products with categories) and
data/price_history.csv (every dated observation).

What this data is, and is not:
* Prices from Göttingen / Berlin / München offer regions, NOT Hof.
* Three sub-sources: open-prices (crowdsourced shelf prices, some years old),
  marktguru-offers (advertised leaflet promotions with limited validity) and
  dm-website (drugstore). The sub-source is kept on every row.
* Rows from marktguru-offers are stored as promotions.

Run:  python -m app.data_collection.import_german_supermarket_prices ../HofPreis-datasets/german-supermarket-prices
(accepts <dir>/data/*.csv and <dir>/*.csv)
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from app.data_collection.common import (canonical_chain, get_category, get_chain, get_source, insert_prices,
                                        mark_imported, upsert_product)
from app.database.connection import SessionLocal, init_db
from app.utils.text import clean_ean, normalize
from app.utils.units import parse_package_size, unit_price

SOURCE = dict(
    name="german-supermarket-prices",
    source_type="dataset",
    url="https://github.com/loukesio/german-supermarket-prices",
    licence="ODbL 1.0 (Open Prices portion © Open Food Facts contributors)",
    coverage_note="Göttingen/Berlin/München offer regions; crowdsourced shelf prices, "
                  "marktguru leaflet offers, dm website. Not Hof-specific.",
)
SCOPE = {"open-prices": ("unknown", "Germany (crowdsourced, location varies)"),
         "marktguru-offers": ("region", "Göttingen/Berlin/München offer regions"),
         "dm-website": ("national", "Germany (dm online)")}


def _ean(v) -> str | None:
    return None if pd.isna(v) else clean_ean(v)


def run(repo_dir: str) -> dict:
    base = Path(repo_dir)
    root = base / "data" if (base / "data" / "price_history.csv").exists() else base  # both layouts
    products = pd.read_csv(root / "prices.csv", dtype={"ean_barcode": str})
    history = pd.read_csv(root / "price_history.csv", dtype={"ean_barcode": str})
    cat_lookup = {(r.retailer, r.product_name): r.category for r in products.itertuples()}

    init_db()
    db = SessionLocal()
    chains, cats, prods = {}, {}, {}
    stats = {"rows_read": len(history), "prices_inserted": 0, "skipped_bad_price": 0, "excluded_labels": {}}
    try:
        src = get_source(db, **SOURCE)
        batch: list[dict] = []
        for r in history.itertuples(index=False):
            if pd.isna(r.price_eur) or r.price_eur <= 0:
                stats["skipped_bad_price"] += 1
                continue
            if canonical_chain(r.retailer) is None:   # not a retail chain (e.g. "Bayern"): excluded and reported
                stats["excluded_labels"][r.retailer] = stats["excluded_labels"].get(r.retailer, 0) + 1
                continue
            chain = get_chain(db, r.retailer, chains)
            raw_cat = cat_lookup.get((r.retailer, r.product_name))
            is_promo = r.source == "marktguru-offers"
            if isinstance(raw_cat, str) and raw_cat.startswith("Angebot ·"):
                raw_cat = raw_cat.split("·", 1)[1].strip()
            cat = get_category(db, raw_cat, cats)
            size = parse_package_size(r.product_name)
            pid = upsert_product(db, dict(
                chain_id=chain.id, name=r.product_name[:400], name_normalized=normalize(r.product_name)[:400],
                ean=_ean(r.ean_barcode), category_id=cat.id if cat else None,
                package_quantity=size.quantity if size else None, package_unit=size.base_unit if size else None,
                package_approximate=size.approximate if size else False,
                size_source="label" if size else None,
            ), prods)
            up = unit_price(float(r.price_eur), size)
            scope, region = SCOPE.get(r.source, ("unknown", None))
            batch.append(dict(
                product_id=pid, chain_id=chain.id, price=float(r.price_eur),
                unit_price=up[0] if up else None, unit_price_unit=up[1] if up else None,
                is_promotion=is_promo, observation_date=pd.to_datetime(r.date).date(),
                price_scope=scope, region=region, source_id=src.id, source_detail=r.source,
            ))
            if len(batch) >= 2000:
                stats["prices_inserted"] += insert_prices(db, batch)
                batch = []
        stats["prices_inserted"] += insert_prices(db, batch)
        mark_imported(src)
        db.commit()
    finally:
        db.close()
    stats["products"] = len(prods)
    return stats


if __name__ == "__main__":
    print(run(sys.argv[1] if len(sys.argv) > 1 else "../datasets/raw/german-supermarket-prices"))
