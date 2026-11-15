"""Shared helpers for importers: get-or-create lookups and bulk inserts.

Importers are idempotent: running one twice does not duplicate prices,
because price_observations has a unique constraint on
(product, date, price, source, sub-source) and inserts use ON CONFLICT DO NOTHING.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.models import Category, Chain, DataSource, PriceObservation, Product

# Canonical chain names and types. Keys are lower-case spellings seen in sources.
CHAINS = {
    "aldi": ("ALDI", "discounter"), "aldi süd": ("ALDI", "discounter"), "aldi sud": ("ALDI", "discounter"),
    "lidl": ("Lidl", "discounter"), "netto": ("Netto", "discounter"), "penny": ("PENNY", "discounter"),
    "norma": ("Norma", "discounter"), "kaufland": ("Kaufland", "supermarket"),
    "rewe": ("REWE", "supermarket"), "edeka": ("EDEKA", "supermarket"), "e-center": ("E-Center", "supermarket"),
    "nahkauf": ("Nahkauf", "supermarket"), "hit": ("HIT", "supermarket"), "v-markt": ("V-MARKT", "supermarket"),
    "cap-markt": ("CAP-Markt", "supermarket"), "wez": ("WEZ", "supermarket"),
    "dm": ("dm", "drugstore"), "rossmann": ("Rossmann", "drugstore"),
}


def canonical_chain(raw_name: str) -> tuple[str, str]:
    """(canonical chain name, chain type) for a retailer label as written in a source."""
    return CHAINS.get(raw_name.strip().lower(), (raw_name.strip(), "supermarket"))


def get_chain(db: Session, raw_name: str, cache: dict) -> Chain:
    name, ctype = canonical_chain(raw_name)
    if name in cache:
        return cache[name]
    chain = db.scalar(select(Chain).where(Chain.name == name))
    if chain is None:
        chain = Chain(name=name, chain_type=ctype)
        db.add(chain)
        db.flush()
    cache[name] = chain
    return chain


def get_category(db: Session, name: str | None, cache: dict) -> Category | None:
    if not name:
        return None
    name = name.strip()
    if name in cache:
        return cache[name]
    cat = db.scalar(select(Category).where(Category.name == name))
    if cat is None:
        cat = Category(name=name)
        db.add(cat)
        db.flush()
    cache[name] = cat
    return cat


def get_source(db: Session, **fields) -> DataSource:
    src = db.scalar(select(DataSource).where(DataSource.name == fields["name"]))
    if src is None:
        src = DataSource(**fields)
        db.add(src)
        db.flush()
    else:
        for k, v in fields.items():
            setattr(src, k, v)
    return src


def upsert_product(db: Session, values: dict, cache: dict) -> int:
    key = (values["chain_id"], values["name_normalized"], values.get("ean"))
    if key in cache:
        return cache[key]
    stmt = insert(Product).values(**values).on_conflict_do_nothing(constraint="uq_product_listing")
    db.execute(stmt)
    pid = db.scalar(select(Product.id).where(
        Product.chain_id == key[0], Product.name_normalized == key[1],
        Product.ean.is_(None) if key[2] is None else Product.ean == key[2]))
    cache[key] = pid
    return pid


def insert_prices(db: Session, rows: list[dict]) -> int:
    if not rows:
        return 0
    stmt = insert(PriceObservation).values(rows).on_conflict_do_nothing(constraint="uq_price_observation")
    return db.execute(stmt).rowcount or 0


def mark_imported(src: DataSource) -> None:
    src.last_successful_import = datetime.now()
