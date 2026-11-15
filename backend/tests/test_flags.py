from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import flags as F

REF = date(2026, 8, 30)


def price(up, d=date(2026, 8, 20), promo=False, unit="kg"):
    return SimpleNamespace(unit_price=up, unit_price_unit=unit, observation_date=d, is_promotion=promo)


def run(vals, own, d=date(2026, 8, 20), promo=False, rows_extra=(), unit="kg"):
    """flags for a product with unit price `own` in a group whose other members have `vals`."""
    rows = [(100 + k, v, unit, date(2026, 8, 1), False) for k, v in enumerate(vals)] + list(rows_extra)
    return F.flags_for(None, 1, 7, price(own, d, promo, unit), REF, cache={(7, REF): rows})


def test_stats_known_example():
    st = F.stats(np.array([1, 2, 3, 4, 100.0]), 100.0)
    assert st["median"] == 3 and st["mad"] == 1 and round(st["robust_z"], 3) == round(0.6745 * 97, 3)
    assert round(st["z"], 3) == round((100 - 22) / np.std([1, 2, 3, 4, 100], ddof=1), 3)
    assert st["percentile"] == 90.0                      # one of five values (the maximum) -> 0.5/5... mid-rank: (4 + 0.5)/5
    assert F.stats(np.array([5.0, 5, 5, 5, 5]), 5.0)["robust_z"] is None      # MAD = 0: no robust score, no flag


def test_deal_high_and_normal():
    base = [9.0, 9.5, 10.0, 10.5, 11.0]
    assert run(base, 5.0).badges == ["possible_deal"]
    assert run(base, 15.0).badges == ["unusually_high"]
    assert run(base, 10.0).badges == []


def test_suspect_price_for_extreme_ratio():
    assert run([9.0, 9.5, 10.0, 10.5, 11.0], 300.0).badges == ["suspect_price"]


def test_minimum_group_size():
    f = run([9.0, 9.5, 10.0], 3.0)                       # 3 others + itself = 4 < 5
    assert f.status == "not_enough_listings" and f.badges == [] and f.baseline_n == 4
    assert run([9.0, 9.5, 10.0, 10.5], 3.0).status == "ok"   # exactly 5


def test_old_prices_are_historical_and_never_a_deal():
    f = run([9.0, 9.5, 10.0, 10.5, 11.0], 3.0, d=date(2026, 3, 1))     # 6 months old: inside baseline, not current
    assert f.badges == ["historical"] and f.current is False
    assert f.robust_z is not None                                      # statistics still reported


def test_baseline_window_excludes_prices_older_than_24_months():
    old = [(200 + k, 2.0, "kg", date(2023, 1, 1), False) for k in range(6)]   # would make 9-11 look expensive if counted
    f = run([9.0, 9.5, 10.0, 10.5, 11.0], 15.0, rows_extra=old)
    assert f.baseline_n == 6 and f.badges == ["unusually_high"]


def test_promotions_are_not_in_baseline_and_not_flagged():
    promos = [(300 + k, 1.0, "kg", date(2026, 8, 1), True) for k in range(10)]
    assert run([9.0, 9.5, 10.0, 10.5, 11.0], 15.0, rows_extra=promos).baseline_n == 6
    p = run([9.0, 9.5, 10.0, 10.5, 11.0], 1.0, promo=True)
    assert p.status == "promotion" and p.badges == []


def test_only_same_unit_is_compared():
    other_unit = [(400 + k, 0.1, "piece", date(2026, 8, 1), False) for k in range(10)]
    assert run([9.0, 9.5, 10.0, 10.5, 11.0], 10.0, rows_extra=other_unit).baseline_n == 6


def test_no_group_or_no_unit_price():
    assert F.flags_for(None, 1, None, price(5.0), REF).status == "no_group"
    assert F.flags_for(None, 1, 7, price(None), REF).status == "no_unit_price"


def test_months_before_and_reference_setting():
    assert F.months_before(date(2026, 8, 30), 24) == date(2024, 8, 28)
    assert F.months_before(date(2026, 1, 15), 2) == date(2025, 11, 15)


def test_weak_match_levels_get_no_deal_badge():
    base = [9.0, 9.5, 10.0, 10.5, 11.0]
    rows = [(100 + k, v, "kg", date(2026, 8, 1), False) for k, v in enumerate(base)]
    for lvl in ("same_product_size_unknown", "similar_other_brand", None):
        f = F.flags_for(None, 1, 7, price(3.0), REF, cache={(7, REF): rows}, match_level=lvl)
        assert f.status == "weak_match_level" and f.badges == []
    f = F.flags_for(None, 1, 7, price(3.0), REF, cache={(7, REF): rows}, match_level="same_variant_other_size")
    assert f.badges == ["possible_deal"]


def test_weak_level_old_price_still_labelled_historical():
    f = F.flags_for(None, 1, 7, price(3.0, d=date(2026, 1, 1)), REF, cache={}, match_level="similar_other_brand")
    assert f.badges == ["historical"] and f.status == "weak_match_level"
