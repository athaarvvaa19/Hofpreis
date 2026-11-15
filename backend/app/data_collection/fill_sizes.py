"""Fill missing package sizes in the database (never overwrites a size read from a label).

Order: (1) ean_match - another listing with the SAME valid EAN has a size and all such
listings agree; (2) open_food_facts - cached lookups from off_sizes. Each filled size records
where it came from in products.size_source. A size is never guessed: conflicting sources are skipped.
unit_price on the product's observations is (re)computed from the new size; the price itself is untouched.

Run:  python -m app.data_collection.fill_sizes
"""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.data_collection.off_sizes import load_cache, size_from_off
from app.database.connection import SessionLocal
from app.database.models import PriceObservation, Product
from app.utils.units import PackageSize, unit_price


def _apply(db: Session, product_id: int, size: PackageSize, source: str) -> None:
    db.execute(update(Product).where(Product.id == product_id).values(
        package_quantity=size.quantity, package_unit=size.base_unit,
        package_approximate=size.approximate, size_source=source))
    for obs in db.scalars(select(PriceObservation).where(
            PriceObservation.product_id == product_id, PriceObservation.unit_price.is_(None))):
        up = unit_price(float(obs.price), size)
        if up:
            obs.unit_price, obs.unit_price_unit = up


def fill_from_ean_matches(db: Session) -> int:
    sized: dict[str, set[tuple[float, str]]] = {}
    for ean, q, u in db.execute(select(Product.ean, Product.package_quantity, Product.package_unit).where(
            Product.ean.is_not(None), Product.package_quantity.is_not(None), Product.package_approximate.is_(False))):
        sized.setdefault(ean, set()).add((q, u))
    n = 0
    for p in db.scalars(select(Product).where(Product.ean.is_not(None), Product.package_quantity.is_(None))):
        vals = sized.get(p.ean)
        if vals and len(vals) == 1:
            q, u = next(iter(vals))
            _apply(db, p.id, PackageSize(q, u), "ean_match")
            n += 1
    return n


def fill_from_off(db: Session) -> int:
    cache = load_cache()
    n = 0
    for p in db.scalars(select(Product).where(Product.ean.is_not(None), Product.package_quantity.is_(None))):
        rec = cache.get(p.ean)
        size = size_from_off(rec.get("product")) if rec else None
        if size:
            _apply(db, p.id, size, "open_food_facts")
            n += 1
    return n


if __name__ == "__main__":
    db = SessionLocal()
    try:
        a = fill_from_ean_matches(db)
        b = fill_from_off(db)
        db.commit()
        print({"ean_match": a, "open_food_facts": b})
    finally:
        db.close()
