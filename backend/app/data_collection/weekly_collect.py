"""Weekly price collection: run a configured collector and store every price as a NEW dated row.

Rules (project rules, enforced here):
  * a price is a new observation; nothing is updated in place; re-running the same file on the
    same day adds nothing (unique constraint + ON CONFLICT DO NOTHING);
  * every row needs a date, a price > 0 and a chain; rows without are REJECTED, never guessed;
  * invalid barcodes are dropped (not repaired); sizes are parsed, never guessed;
  * source, scope and region are stored on every observation; data_sources.last_successful_import is updated.

Collectors (COLLECTORS below). Only `manual` exists. A web collector is NOT included: which Hof
price source to use (official feed, open data, or manual entry) is a decision for the team, and
retailer sites must have their terms and robots.txt checked first.

Manual CSV columns (see datasets/templates/hof_manual_prices_template.csv):
    chain, product, ean, size, price, date (YYYY-MM-DD), store      [optional: region, promotion]

Run:    python -m app.data_collection.weekly_collect manual path/to/hof_prices.csv
Cron:   see documentation/weekly-collection.md
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

from app.data_collection.common import (canonical_chain, get_chain, get_source, insert_prices, mark_imported, upsert_product)
from app.database.connection import SessionLocal, init_db
from app.utils.text import clean_ean, normalize
from app.utils.units import parse_package_size, unit_price

REQUIRED = ["chain", "product", "price", "date"]
MANUAL_SOURCE = dict(name="manual-hof-shelf", source_type="manual", url=None,
                     licence="Own observations (team members)", coverage_note="Prices noted by hand in stores in Hof.")


def parse_manual_rows(df: pd.DataFrame) -> tuple[list[dict], list[tuple[int, str]]]:
    """Validate rows. Returns (accepted records, [(csv line number, reason)])."""
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"CSV is missing columns: {missing}")
    ok, bad = [], []
    for n, r in enumerate(df.to_dict("records"), start=2):  # line 1 is the header
        try:
            price = float(str(r["price"]).replace(",", "."))
        except ValueError:
            bad.append((n, "price is not a number")); continue
        if not price > 0:
            bad.append((n, "price must be > 0")); continue
        try:
            d = date.fromisoformat(str(r["date"]).strip())
        except ValueError:
            bad.append((n, "date missing or not YYYY-MM-DD (dates are never guessed)")); continue
        if d > date.today():
            bad.append((n, "date is in the future")); continue
        chain, product = str(r["chain"]).strip(), str(r["product"]).strip()
        if not chain or chain == "nan" or not product or product == "nan":
            bad.append((n, "chain and product are required")); continue
        if canonical_chain(chain) is None:
            bad.append((n, f"unknown chain {chain!r}: add it to CHAINS in data_collection/common.py")); continue
        raw_ean = r.get("ean")
        ean = None if pd.isna(raw_ean) else clean_ean(str(raw_ean).strip())
        size_text = r.get("size")
        size = parse_package_size(size_text if isinstance(size_text, str) else None) or parse_package_size(product)
        store = r.get("store")
        ok.append(dict(chain=chain, name=product[:400], ean=ean, size=size, price=price, date=d,
                       store=None if pd.isna(store) else str(store)[:120],
                       region=r.get("region") if isinstance(r.get("region"), str) else "Hof",
                       promotion=str(r.get("promotion", "")).strip().lower() in ("1", "true", "yes", "ja"),
                       ean_dropped=bool(not pd.isna(raw_ean) and ean is None)))
    return ok, bad


def collect_manual(path: str) -> tuple[list[dict], list[tuple[int, str]]]:
    return parse_manual_rows(pd.read_csv(path, dtype={"ean": str}))


COLLECTORS = {"manual": collect_manual}


def run(collector: str, arg: str) -> dict:
    records, rejected = COLLECTORS[collector](arg)
    init_db()
    db = SessionLocal()
    stats = {"read": len(records) + len(rejected), "rejected": len(rejected), "inserted": 0,
             "invalid_ean_dropped": sum(r["ean_dropped"] for r in records)}
    try:
        src = get_source(db, **MANUAL_SOURCE)
        chains, prods, batch = {}, {}, []
        for r in records:
            chain = get_chain(db, r["chain"], chains)
            size = r["size"]
            pid = upsert_product(db, dict(
                chain_id=chain.id, name=r["name"], name_normalized=normalize(r["name"])[:400], ean=r["ean"],
                package_quantity=size.quantity if size else None, package_unit=size.base_unit if size else None,
                package_approximate=size.approximate if size else False, size_source="label" if size else None), prods)
            up = unit_price(r["price"], size)
            batch.append(dict(product_id=pid, chain_id=chain.id, price=r["price"],
                              unit_price=up[0] if up else None, unit_price_unit=up[1] if up else None,
                              is_promotion=r["promotion"], observation_date=r["date"], price_scope="store",
                              region=r["region"], source_id=src.id, source_detail=r["store"]))
        stats["inserted"] = insert_prices(db, batch)
        if records:
            mark_imported(src)
        db.commit()
    finally:
        db.close()
    for line, why in rejected:
        print(f"  rejected line {line}: {why}")
    print(f"{collector}: {stats}")
    return stats


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in COLLECTORS:
        raise SystemExit(f"usage: weekly_collect.py {{{'|'.join(COLLECTORS)}}} <path>")
    run(sys.argv[1], sys.argv[2])
