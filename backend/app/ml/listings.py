"""Load product listings straight from the dataset CSVs, with the importers' own cleaning.

This bypasses PostgreSQL (for experiments and notebooks) but reuses exactly the same
functions the importers use (canonical_chain, clean_ean, normalize, parse_package_size),
so a listing here is the same listing that ends up in the `products` table:
one row per (chain, normalised name, valid EAN), with its latest price attached.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from app.data_collection.common import canonical_chain
from app.utils.text import clean_ean, normalize
from app.utils.units import parse_package_size, reference_unit_price

_REPO = Path(__file__).resolve().parents[3]
# scripts/download_datasets.sh puts the data in datasets/raw/; older setups used a HofPreis-datasets/ folder
DATASETS = next((p for p in (_REPO / "HofPreis-datasets", _REPO / "datasets" / "raw") if p.is_dir()), _REPO / "datasets" / "raw")
REWE_OBSERVED = "2024-12-12"  # bavaria.csv last updated 12 Dec 2024 (stated by the project owner)


def _root(base: Path) -> Path:
    return base / "data" if (base / "data").is_dir() else base


def _size_cols(text_sources: list[str | None]) -> dict:
    size = None
    for t in text_sources:
        size = parse_package_size(t)
        if size:
            break
    return dict(size_qty=size.quantity if size else None, size_unit=size.base_unit if size else None,
                size_approx=size.approximate if size else False)


def load_crowd(base: Path | None = None) -> pd.DataFrame:
    root = _root((base or DATASETS) / "german-supermarket-prices")
    prods = pd.read_csv(root / "prices.csv", dtype={"ean_barcode": str})
    hist = pd.read_csv(root / "price_history.csv", dtype={"ean_barcode": str})
    cat = {(r.retailer, r.product_name): r.category for r in prods.itertuples()}
    hist = hist[hist.price_eur.notna() & (hist.price_eur > 0)].copy()
    hist = hist[hist.retailer.map(lambda r: canonical_chain(r) is not None)].copy()  # whitelist, as in the importer
    hist["chain"] = hist.retailer.map(lambda r: canonical_chain(r)[0])
    hist["chain_type"] = hist.retailer.map(lambda r: canonical_chain(r)[1])
    hist["ean"] = hist.ean_barcode.map(lambda v: None if pd.isna(v) else clean_ean(v))
    hist["name"] = hist.product_name.astype(str).str.slice(0, 400)
    hist["name_normalized"] = hist.name.map(lambda n: normalize(n)[:400])
    hist["category"] = [cat.get((r, n)) for r, n in zip(hist.retailer, hist.product_name)]
    hist["date"] = pd.to_datetime(hist["date"])
    hist = hist.sort_values("date")
    g = hist.groupby(["chain", "name_normalized", "ean"], dropna=False, sort=False)
    out = g.agg(chain_type=("chain_type", "last"), name=("name", "last"), category=("category", "last"),
                sub_source=("source", "last"), price=("price_eur", "last"), price_date=("date", "last"),
                n_obs=("price_eur", "size")).reset_index()
    out["brand"] = None
    out["source"] = "german-supermarket-prices"
    sz = pd.DataFrame([_size_cols([n]) for n in out.name])
    return pd.concat([out, sz], axis=1)


def load_rewe(base: Path | None = None, state: str = "bavaria") -> pd.DataFrame:
    root = _root((base or DATASETS) / "rewe-price-data")
    df = pd.read_csv(root / f"{state}.csv", dtype={"ean": str})
    df = df.drop_duplicates(subset=["ean", "name", "price"])
    df = df[df.price.notna() & (df.price > 0)].copy()
    df["ean"] = [clean_ean(e) if isinstance(e, str) else None for e in df.ean]
    df["name_normalized"] = df.name.astype(str).map(lambda n: normalize(n)[:400])
    df["name"] = df.name.astype(str).str.slice(0, 400)
    df["brand"] = df.brand.where(df.brand.notna(), None)
    g = df.groupby(["name_normalized", "ean"], dropna=False, sort=False)
    out = g.agg(name=("name", "first"), brand=("brand", "first"), category=("category", "first"),
                grammage=("grammage", "first"), price=("price", "min"), n_obs=("price", "size")).reset_index()
    out["chain"], out["chain_type"] = "REWE", "supermarket"
    out["sub_source"] = f"rewe-{state}"
    out["source"] = f"rewe-price-data-{state}"
    out["price_date"] = pd.Timestamp(REWE_OBSERVED)
    sz = pd.DataFrame([_size_cols([g_, n]) for g_, n in zip(out.grammage, out.name)])
    return pd.concat([out.drop(columns="grammage"), sz], axis=1)


def load_all(base: Path | None = None) -> pd.DataFrame:
    df = pd.concat([load_crowd(base), load_rewe(base)], ignore_index=True)
    df.insert(0, "listing_id", range(len(df)))
    return df
