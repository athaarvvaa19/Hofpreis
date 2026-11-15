"""Discount / anomaly flags for unit prices, computed on the fly (method version FLAG_VERSION).

Idea: detect against the PRODUCT GROUP, not against a product's own history (98% of products have a single price).
Context that is respected:
  * windows are relative to the newest observation in the data (settings.reference_date overrides it, e.g. today's
    date once weekly Hof collection runs):
      current   = price observed within CURRENT_DAYS (90) of the reference date -> only these can get deal / high badges
      baseline  = prices within BASELINE_MONTHS (24) of the reference date      -> statistics are computed on these
      older prices are "historical": never a deal badge
  * leaflet promotions (is_promotion) are discounts by definition: excluded from the baseline, shown as "Offer" only
  * badges are only given to listings whose own match level is exact or same_variant_other_size, and only such listings
    enter the baseline (same_product_size_unknown and similar links are too weak); prices per the SAME unit
    (kg / l / piece) and known sizes only. The deal / high badges are EXPERIMENTAL (the 30-item hand checks in
    documentation/sprint-3-results.md show the precision)
  * a group needs at least MIN_LISTINGS comparable listings, otherwise nothing is flagged ("not enough comparable listings")
Flags use the ROBUST score (median / MAD); the plain z-score and the percentile are reported next to it.
The baseline mixes prices from different dates and regions; every response carries that caveat. Not Hof prices.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.models import PriceObservation, Product

FLAG_VERSION = "flags-v2"
CURRENT_DAYS = 90
BASELINE_MONTHS = 24
MIN_LISTINGS = 5
DEAL_Z = -2.0         # robust z <= -2.0: possible deal
HIGH_Z = 2.0          # robust z >= +2.0: unusually high
SUSPECT_Z = 6.0       # |robust z| >= 6 and a >5x ratio to the median: suspect price (often a size/parse problem)
BADGE_LEVELS = ("exact", "same_variant_other_size")
CAVEAT = ("Baseline = comparable listings of the same product group with prices from the last 24 months, "
          "from different dates and regions (not Hof).")


def months_before(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    return date(y, m + 1, min(d.day, 28))


def stats(values: np.ndarray, v: float) -> dict:
    """mean/std z-score, median/MAD robust score and percentile of v within values (v is part of values)."""
    x = np.asarray(values, float)
    med = float(np.median(x)); mad = float(np.median(np.abs(x - med)))
    std = float(np.std(x, ddof=1)) if len(x) > 1 else 0.0
    z = (v - float(np.mean(x))) / std if std > 0 else None
    rz = 0.6745 * (v - med) / mad if mad > 0 else None
    pct = 100.0 * (np.sum(x < v) + 0.5 * np.sum(x == v)) / len(x)
    return dict(z=z, robust_z=rz, percentile=float(pct), median=med, mad=mad, n=len(x))


@dataclass
class Flags:
    version: str = FLAG_VERSION
    badges: list[str] = field(default_factory=list)   # possible_deal / unusually_high / suspect_price / historical
    status: str = "ok"                                # ok / no_group / no_unit_price / not_enough_listings / promotion
    z: float | None = None
    robust_z: float | None = None
    percentile: float | None = None
    baseline_n: int = 0
    baseline_median: float | None = None
    unit: str | None = None
    price_date: date | None = None
    current: bool = False
    caveat: str = CAVEAT


def reference_date(db: Session) -> date | None:
    return settings.reference_date or db.scalar(select(func.max(PriceObservation.observation_date)))


def decide(st: dict | None, v: float, is_current: bool) -> list[str]:
    """Badges from the statistics. Historical prices never get deal / high badges."""
    if not is_current:
        return ["historical"]
    if not st or st["robust_z"] is None:
        return []
    rz, med = st["robust_z"], st["median"]
    out = []
    if abs(rz) >= SUSPECT_Z and med > 0 and (v > 5 * med or v < med / 5):
        out.append("suspect_price")
    elif rz <= DEAL_Z:
        out.append("possible_deal")
    elif rz >= HIGH_Z:
        out.append("unusually_high")
    return out


def group_baseline(db: Session, group_id: int, ref: date) -> list[tuple[int, float, str, date, bool]]:
    """(product_id, unit_price, unit, observation_date, is_promotion) of the latest price of each confident group member."""
    from app.services.product_service import _latest_prices   # local import: product_service imports this module's schema
    ids = list(db.scalars(select(Product.id).where(Product.product_group_id == group_id, Product.match_level.in_(BADGE_LEVELS))))
    latest = _latest_prices(db, ids)
    return [(i, p.unit_price, p.unit_price_unit, p.observation_date, p.is_promotion) for i, p in latest.items()
            if p.unit_price is not None and p.unit_price_unit and p.observation_date]


def flags_for(db: Session, product_id: int, group_id: int | None, price, ref: date | None, cache: dict | None = None,
              match_level: str | None = "exact") -> Flags:
    """price: the PriceObservation shown for the product (its latest)."""
    f = Flags(price_date=price.observation_date if price else None, unit=price.unit_price_unit if price else None)
    if price is None or ref is None or price.observation_date is None:
        f.status = "no_unit_price"; return f
    f.current = price.observation_date >= ref - timedelta(days=CURRENT_DAYS)
    if price.is_promotion:
        f.status = "promotion"; return f                 # leaflet offer: already a discount, shown as "Offer"
    if price.unit_price is None:
        f.status = "no_unit_price"; return f
    if not f.current:
        f.badges = ["historical"]
    if group_id is None:
        f.status = "no_group"; return f
    if match_level not in BADGE_LEVELS:                  # same_product_size_unknown / similar: no deal or high badge
        f.status = "weak_match_level"; return f
    key = (group_id, ref)
    if cache is not None and key in cache:
        rows = cache[key]
    else:
        rows = group_baseline(db, group_id, ref)
        if cache is not None:
            cache[key] = rows
    start = months_before(ref, BASELINE_MONTHS)
    vals = [r[1] for r in rows if r[2] == price.unit_price_unit and r[3] >= start and not r[4] and r[0] != product_id]
    vals.append(price.unit_price)                        # the product itself is part of its baseline
    if len(vals) < MIN_LISTINGS:
        f.status = "not_enough_listings"; f.baseline_n = len(vals); return f
    st = stats(np.array(vals), price.unit_price)
    f.z, f.robust_z, f.percentile = st["z"], st["robust_z"], st["percentile"]
    f.baseline_n, f.baseline_median = st["n"], st["median"]
    f.badges = decide(st, price.unit_price, f.current)
    return f
