"""Pair features for the matching models.

Rules for what may be a feature:
  * NEVER the EAN or anything derived from it (the EAN defines the label).
  * sizes are the ones parsed from the NAME / REWE grammage only (not EAN-filled or OFF-filled,
    which would leak the label).
  * price is optional (prices come from different dates and regions), so features are split
    into FEATURES_NO_PRICE and FEATURES_WITH_PRICE.
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
from rapidfuzz import fuzz

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_TOKEN = re.compile(r"[a-z0-9]+")
# size / pack tokens are handled by dedicated features, do not count them as "numbers" twice
_STOP = {"g", "kg", "ml", "l", "st", "stuck", "stk"}

FEATURES_NO_PRICE = [
    "fz_ratio", "fz_token_set", "fz_token_sort", "fz_partial", "tfidf_cos", "emb_cos",
    "jaccard", "first_token_eq", "len_ratio", "brand_match", "size_both", "size_same_unit", "size_ratio",
    "num_jaccard", "pct_both", "pct_equal", "cat_match",
]
FEATURES_WITH_PRICE = FEATURES_NO_PRICE + ["price_ratio"]


def tokens(s: str) -> set[str]:
    return {t for t in _TOKEN.findall(s or "") if t not in _STOP}


def numbers(s: str) -> set[str]:
    return {f"{float(n):g}" for n in _NUMBER.findall((s or "").replace(",", "."))}


def percents(s: str) -> set[float]:
    return {float(m.replace(",", ".")) for m in _PERCENT.findall(s or "")}


def _brand(x) -> str | None:
    if x is None or (isinstance(x, float) and np.isnan(x)) or str(x).lower() in ("none", "", "nan"):
        return None
    return str(x).lower().strip()


def pair_features(pairs: pd.DataFrame, tfidf_cos: np.ndarray, emb_cos: np.ndarray | None = None) -> pd.DataFrame:
    """Feature matrix for pairs (columns a_* / b_* as built by app.ml.pairs). tfidf/emb cosines are precomputed."""
    rows = []
    for r, t in zip(pairs.itertuples(index=False), tfidf_cos):
        na, nb = r.a_name_normalized, r.b_name_normalized
        ta, tb = tokens(na), tokens(nb)
        ba, bb = _brand(r.a_brand), _brand(r.b_brand)
        sa, sb = r.a_size_qty, r.b_size_qty
        both = pd.notna(sa) and pd.notna(sb)
        same_unit = both and r.a_size_unit == r.b_size_unit
        pa, pb = percents(r.a_name), percents(r.b_name)
        xa, xb = numbers(na) - {str(int(x)) for x in pa}, numbers(nb) - {str(int(x)) for x in pb}
        ca, cb = (r.a_category or ""), (r.b_category or "")
        rows.append(dict(
            fz_ratio=fuzz.ratio(na, nb) / 100, fz_token_set=fuzz.token_set_ratio(na, nb) / 100,
            fz_token_sort=fuzz.token_sort_ratio(na, nb) / 100, fz_partial=fuzz.partial_ratio(na, nb) / 100,
            tfidf_cos=t, jaccard=len(ta & tb) / max(1, len(ta | tb)),
            first_token_eq=float(bool(ta) and bool(tb) and na.split()[:1] == nb.split()[:1]),
            len_ratio=min(len(na), len(nb)) / max(1, max(len(na), len(nb))),
            brand_match=np.nan if (ba is None or bb is None) else float(ba == bb or ba in nb or bb in na),
            size_both=float(both), size_same_unit=float(same_unit),
            size_ratio=(min(sa, sb) / max(sa, sb)) if same_unit and max(sa, sb) > 0 else np.nan,
            num_jaccard=len(xa & xb) / max(1, len(xa | xb)) if (xa or xb) else np.nan,
            pct_both=float(bool(pa) and bool(pb)), pct_equal=float(pa == pb) if (pa and pb) else np.nan,
            cat_match=float(ca == cb) if (ca and cb) else np.nan,
            price_ratio=(min(r.a_price, r.b_price) / max(r.a_price, r.b_price)) if r.a_price and r.b_price else np.nan,
        ))
    f = pd.DataFrame(rows)
    f["emb_cos"] = emb_cos if emb_cos is not None else np.nan
    return f
