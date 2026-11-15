"""Look up package sizes by EAN at Open Food Facts (OFF).

Data © Open Food Facts contributors, licensed ODbL 1.0 (https://world.openfoodfacts.org).
Keep that attribution wherever these sizes are shown. This module is deliberately polite:
  * one request at a time, at most ~1.4 requests/second (OFF allows 100 product reads/minute)
  * a descriptive User-Agent
  * every response (also "not found") is cached on disk, so a run can be stopped and resumed
    and nothing is ever requested twice.

Run (no database needed; fills the cache and prints coverage):
    python -m app.data_collection.off_sizes [--limit 500]
The database step that applies the cached sizes lives in app.data_collection.fill_sizes.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from app.utils.units import PackageSize, parse_package_size

API = "https://world.openfoodfacts.org/api/v2/product/{ean}?fields=quantity,product_quantity,product_quantity_unit"
USER_AGENT = "HofPreis/0.1 (university student project; price comparison for students in Hof)"
CACHE = Path(__file__).resolve().parents[3] / "datasets" / "processed" / "off_cache.jsonl"
MIN_INTERVAL = 0.7  # seconds between requests


def size_from_off(product: dict | None) -> PackageSize | None:
    """Size from an OFF product dict: the printed `quantity` text first, else the numeric fields."""
    if not product:
        return None
    size = parse_package_size(product.get("quantity"))
    if size:
        return size
    q, unit = product.get("product_quantity"), (product.get("product_quantity_unit") or "").lower()
    try:
        q = float(q)
    except (TypeError, ValueError):
        return None
    if q > 0 and unit in ("g", "ml", "kg", "l", "cl"):
        return parse_package_size(f"{q:g} {unit}")
    return None


def load_cache(path: Path = CACHE) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["ean"]] = rec
    return out


def fetch(ean: str) -> dict:
    """One OFF request. Returns a cache record; network errors raise (not cached, retried next run)."""
    req = urllib.request.Request(API.format(ean=ean), headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {"ean": ean, "found": False}
        raise
    product = body.get("product") if body.get("status") == 1 else None
    return {"ean": ean, "found": bool(product), "product": product}


def lookup_many(eans: list[str], cache_path: Path = CACHE, fetcher=fetch, sleep=time.sleep, limit: int | None = None) -> dict[str, dict]:
    """Fetch every EAN not yet cached (resumable). Returns the full cache."""
    cache = load_cache(cache_path)
    todo = [e for e in dict.fromkeys(eans) if e not in cache]
    if limit is not None:
        todo = todo[:limit]
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with cache_path.open("a") as f:
        for n, ean in enumerate(todo, 1):
            try:
                rec = fetcher(ean)
            except Exception as e:  # noqa: BLE001 - network hiccup: skip, retry on the next run
                print(f"  {ean}: {e}")
                sleep(MIN_INTERVAL * 5)
                continue
            cache[ean] = rec
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
            if n % 100 == 0:
                print(f"  fetched {n}/{len(todo)}")
            sleep(MIN_INTERVAL)
    return cache


def candidate_eans() -> list[str]:
    """Valid EANs of listings that still have no size after label parsing and EAN matching."""
    from app.ml.listings import load_all
    d = load_all()
    have = d[d.size_qty.notna() & d.ean.notna()]
    ok = have.groupby("ean")[["size_qty", "size_unit"]].nunique().max(axis=1) <= 1
    known = set(ok[ok].index)
    return sorted(set(d[d.size_qty.isna() & d.ean.notna() & ~d.ean.isin(known)].ean))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="max new requests this run")
    args = ap.parse_args()
    eans = candidate_eans()
    print(f"{len(eans)} candidate EANs; cache has {len(load_cache())}")
    cache = lookup_many(eans, limit=args.limit)
    got = sum(1 for e in eans if e in cache and size_from_off(cache[e].get("product")))
    print(f"cached {sum(e in cache for e in eans)}/{len(eans)}; usable size for {got}")
