"""Import a REWE product snapshot from L480/rewe-price-data.

Source: https://github.com/L480/rewe-price-data (code: Apache-2.0; the data
itself was collected from REWE's online shop, so check terms before any
public deployment).

What this data is, and is not:
* One REWE market in Bavaria (exact market not stated), NOT Hof.
* The CSV has no date column. The observation date is taken from the file's
  last git commit date (passed in, or read with `git log`), never guessed.
* The 'sale' column marks discounted items; no pre-discount price is given.

Run:  python -m app.data_collection.import_rewe ../datasets/raw/rewe-price-data/data/bavaria.csv 2024-12-12
"""
from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from app.data_collection.common import (get_category, get_chain, get_source, insert_prices,
                                        mark_imported, upsert_product)
from app.database.connection import SessionLocal, init_db
from app.utils.text import clean_ean, normalize
from app.utils.units import parse_package_size, reference_unit_price, unit_price


def file_commit_date(csv_path: Path) -> date | None:
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cs", "--", csv_path.name],
                             cwd=csv_path.parent, capture_output=True, text=True, check=True).stdout.strip()
        return date.fromisoformat(out) if out else None
    except Exception:
        return None


def run(csv_file: str, observed: str | None = None) -> dict:
    path = Path(csv_file)
    obs_date = date.fromisoformat(observed) if observed else file_commit_date(path)
    if obs_date is None:
        raise SystemExit("No observation date: pass it explicitly (YYYY-MM-DD). Refusing to guess.")
    region_name = path.stem.replace("-", " ").title()

    df = pd.read_csv(path, dtype={"ean": str})
    raw = len(df)
    df = df.drop_duplicates(subset=["ean", "name", "price"])  # same item listed in several categories

    init_db()
    db = SessionLocal()
    chains, cats, prods = {}, {}, {}
    stats = {"rows_read": raw, "after_dedup": len(df), "prices_inserted": 0}
    try:
        src = get_source(db, name=f"rewe-price-data-{path.stem}", source_type="dataset",
                         url="https://github.com/L480/rewe-price-data",
                         licence="Repository code Apache-2.0; data from REWE online shop",
                         coverage_note=f"One REWE market in {region_name} (market not stated). Not Hof-specific.")
        chain = get_chain(db, "REWE", chains)
        batch = []
        for r in df.itertuples(index=False):
            if pd.isna(r.price) or r.price <= 0:
                continue
            cat = get_category(db, r.category, cats)
            size = parse_package_size(r.grammage) or parse_package_size(r.name)
            pid = upsert_product(db, dict(
                chain_id=chain.id, name=str(r.name)[:400], name_normalized=normalize(r.name)[:400],
                brand=None if pd.isna(r.brand) else str(r.brand)[:120], ean=clean_ean(r.ean) if isinstance(r.ean, str) else None,
                category_id=cat.id if cat else None, image_url=None if pd.isna(r.image) else r.image,
                package_quantity=size.quantity if size else None, package_unit=size.base_unit if size else None,
                package_approximate=size.approximate if size else False,
                size_source="label" if size else None, package_label=str(r.grammage)[:120],
            ), prods)
            # prefer the unit price REWE printed itself; else compute it
            ref = reference_unit_price(r.grammage)
            up = ref if ref else unit_price(float(r.price), size)
            batch.append(dict(
                product_id=pid, chain_id=chain.id, price=float(r.price),
                unit_price=up[0] if up else None, unit_price_unit=up[1] if up else None,
                is_promotion=bool(r.sale), observation_date=obs_date,
                price_scope="store", region=f"{region_name} (one REWE market)",
                source_id=src.id, source_detail=path.name,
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
    stats["observation_date"] = str(obs_date)
    return stats


if __name__ == "__main__":
    args = sys.argv[1:]
    print(run(args[0] if args else "../datasets/raw/rewe-price-data/data/bavaria.csv", args[1] if len(args) > 1 else None))
