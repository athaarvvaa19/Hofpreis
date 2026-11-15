"""The matching model used by the app: gradient-boosted classifier WITHOUT price and WITHOUT embeddings.

Why no embeddings: the pretrained model adds no measurable F1 here (0.825 with vs 0.824 without, 5 seeds) but would
need torch at runtime. Why no price: prices come from different dates and regions.

  python -m app.ml.matching.predict      # (re)trains on the train split (seed 42), tunes cut-offs on val, saves
                                         #   app/ml/models/matching_clf.joblib  (+ matching_clf.json)

A prediction is a model estimate with a score, never a fact. Cut-offs are tuned on the validation split only and
have NOT yet been checked on hand labels.
"""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from app.ml.matching.approaches import Classifier, TfidfScorer
from app.ml.matching.evaluate import PAIRS, Fitted, listing_table, metrics
from app.ml.matching.features import FEATURES_NO_PRICE, pair_features
from app.utils.text import normalize

MODEL_DIR = Path(__file__).resolve().parents[1] / "models"
MODEL_FILE, META_FILE = MODEL_DIR / "matching_clf.joblib", MODEL_DIR / "matching_clf.json"
LISTING_FIELDS = ["listing_id", "chain", "name", "name_normalized", "brand", "ean", "category", "size_qty", "size_unit",
                  "price", "price_date", "source", "sub_source"]
PRECISION_TARGET = 0.95


def _frame(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    """Two aligned listing frames -> pair frame with a_* / b_* columns (price is deliberately NaN)."""
    out = {}
    for pre, f in (("a_", a), ("b_", b)):
        for c in LISTING_FIELDS:
            out[pre + c] = f[c].to_numpy() if c in f.columns else [None] * len(f)
        out[pre + "price"] = np.full(len(f), np.nan)
    return pd.DataFrame(out)


def _prep(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "name_normalized" not in df.columns:
        df["name_normalized"] = [normalize(str(n))[:400] for n in df["name"]]
    return df


@lru_cache(maxsize=1)
def load() -> dict:
    bundle = joblib.load(MODEL_FILE)
    bundle["meta"] = json.loads(META_FILE.read_text())
    return bundle


def _features(pairs: pd.DataFrame, bundle: dict, counterfactual_size: bool = False) -> pd.DataFrame:
    cos = np.asarray(bundle["tfidf"].transform(pairs.a_name_normalized).multiply(bundle["tfidf"].transform(pairs.b_name_normalized)).sum(axis=1)).ravel()
    f = pair_features(pairs, cos, None)
    if counterfactual_size:   # "what if the sizes were equal": judge name / brand / variant only
        both = (pairs.a_size_qty.notna() & pairs.b_size_qty.notna() & (pairs.a_size_unit == pairs.b_size_unit)).to_numpy()
        f.loc[both, ["size_both", "size_same_unit", "size_ratio"]] = 1.0
    return f


def score_pairs(a: pd.DataFrame, b: pd.DataFrame, counterfactual_size: bool = False) -> np.ndarray:
    """Batch scores in [0, 1] for row-aligned listing frames a and b (columns: name, brand, size_qty, size_unit, category)."""
    bundle = load()
    pairs = _frame(_prep(a), _prep(b))
    return bundle["model"].predict_proba(_features(pairs, bundle, counterfactual_size)[bundle["cols"]])[:, 1]


def score_pair(a: dict, b: dict, counterfactual_size: bool = False) -> float:
    return float(score_pairs(pd.DataFrame([a]), pd.DataFrame([b]), counterfactual_size)[0])


def calibrate(fit: Fitted, clf: Classifier, bundle: dict) -> dict:
    """Cut-offs from the VALIDATION split only."""
    val = fit.val
    s = clf.score(fit._features(val))
    y = val.label.to_numpy()
    equal = (val.a_size_qty.notna() & val.b_size_qty.notna() & (val.a_size_unit == val.b_size_unit) & (val.a_size_qty == val.b_size_qty)).to_numpy()
    # t_hi: lowest score with precision >= 0.95 on val pairs whose two sizes are known and equal
    t_hi = None
    for t in np.unique(np.round(s[equal], 4)):
        sel = equal & (s >= t)
        if sel.sum() >= 30 and y[sel].mean() >= PRECISION_TARGET:
            t_hi = float(t); break
    from app.ml.matching.evaluate import best_threshold
    t_lo = best_threshold(y, s)  # F1-optimal: the "same product?" decision point
    def prec(mask): return float(y[mask].mean()) if mask.sum() else float("nan")
    return dict(
        t_hi=t_hi, t_lo=t_lo, precision_target=PRECISION_TARGET,
        n_val_pairs=int(len(y)), n_val_equal_size=int(equal.sum()),
        precision_at_hi_equal_size=prec(equal & (s >= t_hi)) if t_hi is not None else None,
        n_at_hi_equal_size=int((equal & (s >= t_hi)).sum()) if t_hi is not None else 0,
        precision_at_lo_all=prec(s >= t_lo), n_at_lo_all=int((s >= t_lo).sum()),
        precision_in_similar_band=prec((s >= t_lo) & (s < (t_hi if t_hi is not None else 1.0))),
        n_in_similar_band=int(((s >= t_lo) & (s < (t_hi if t_hi is not None else 1.0))).sum()),
    )


def train_and_save(seed: int = 42) -> dict:
    pairs = pd.read_parquet(PAIRS)
    fit = Fitted(pairs, seed, embeddings=False)
    clf = fit.clfs["classifier_no_price"]
    test = pairs[pairs.split == "test"].reset_index(drop=True)
    st = clf.score(fit._features(test))
    bundle = dict(tfidf=fit.tfidf.vec, model=clf.model, cols=clf.cols)
    cal = calibrate(fit, clf, bundle)
    meta = dict(version=f"clf-nopr-{date.today():%Y%m%d}-s{seed}", trained=str(date.today()), seed=seed,
                features=clf.cols, train_pairs=len(fit.train), val_pairs=len(fit.val), test_pairs=len(test),
                test_metrics_at_f1_threshold={k: float(v) for k, v in metrics(test, st, cal["t_lo"]).items()},
                cutoffs=cal,
                note="Tuned on the validation split only; not yet checked on hand labels. A match is a model prediction, never a fact.")
    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(bundle, MODEL_FILE, compress=3)
    META_FILE.write_text(json.dumps(meta, indent=1))
    load.cache_clear()
    return meta


if __name__ == "__main__":
    m = train_and_save()
    print(json.dumps(m, indent=1)); print("model size KB:", MODEL_FILE.stat().st_size // 1024)
