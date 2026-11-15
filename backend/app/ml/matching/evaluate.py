"""Evaluate the five matching approaches on the pair set.

Protocol
  * Splits come from the `split` column of the pairs file (by EAN). Thresholds are tuned on `val`
    (maximise F1) and metrics are reported on `test` only. TF-IDF is fitted on train listings only.
  * Metrics: precision, recall, F1, PR-AUC (average precision), false-match rate on hard negatives
    (pair_type == hard_sim) and Recall@1 (below).
  * Recall@1: for each test listing `a` that has a true partner in the test split, candidates are the
    test listings of OTHER chains: the true partners + the 100 nearest by TF-IDF + 100 random ones.
    Recall@1 = share of queries whose top-scored candidate has the same EAN. (A pool, not the whole
    catalogue, so absolute values are optimistic; compare approaches against each other.)
  * The EAN is never a feature (see features.py).

Run:  python -m app.ml.matching.evaluate [--seeds 42] [--no-embeddings]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_fscore_support

from app.ml.matching.approaches import (Classifier, EmbeddingScorer, TfidfScorer, fuzzy_score, rules_score)
from app.ml.matching.features import pair_features
from app.ml.pairs import COLS, build_pairs, check_no_leakage
from app.ml.listings import load_all

PAIRS = Path(__file__).resolve().parents[4] / "datasets" / "processed" / "pairs.parquet"
RESULTS_JSON = Path(__file__).resolve().parents[4] / "documentation" / "matching-results.json"


def best_threshold(y, s) -> float:
    cands = np.unique(np.round(s, 4))
    best, thr = -1.0, 0.5
    for t in cands:
        p, r, f, _ = precision_recall_fscore_support(y, s >= t, average="binary", zero_division=0)
        if f > best:
            best, thr = f, t
    return float(thr)


def metrics(df: pd.DataFrame, s: np.ndarray, thr: float) -> dict:
    y = df.label.to_numpy(); pred = s >= thr
    p, r, f, _ = precision_recall_fscore_support(y, pred, average="binary", zero_division=0)
    hard = (df.pair_type == "hard_sim").to_numpy()
    return dict(precision=p, recall=r, f1=f, pr_auc=average_precision_score(y, s),
                hard_neg_false_match=float(pred[hard].mean()) if hard.any() else float("nan"), threshold=thr)


def listing_table(pairs: pd.DataFrame) -> pd.DataFrame:
    parts = []
    for pre in ("a_", "b_"):
        sub = pairs[[c for c in pairs.columns if c.startswith(pre)]].copy()
        sub.columns = [c[2:] for c in sub.columns]
        parts.append(sub)
    return pd.concat(parts).drop_duplicates("listing_id").reset_index(drop=True)


def retrieval_pool(test_pairs: pd.DataFrame, tfidf: TfidfScorer, seed: int, n_near=100, n_rand=100) -> pd.DataFrame:
    """Query/candidate pairs for Recall@1 (see module docstring)."""
    rng = np.random.default_rng(seed)
    L = listing_table(test_pairs)
    X = tfidf.vec.transform(L.name_normalized)
    pos = test_pairs[test_pairs.label == 1]
    queries = sorted(set(pos.a_listing_id) | set(pos.b_listing_id))
    qi = {lid: i for i, lid in enumerate(L.listing_id)}
    rows = []
    for q in queries:
        i = qi[q]; a = L.iloc[i]
        cand = np.where(L.chain.to_numpy() != a.chain)[0]
        true = cand[L.ean.to_numpy()[cand] == a.ean]
        others = np.setdiff1d(cand, true)
        sims = (X[others] @ X[i].T).toarray().ravel()
        near = others[np.argsort(-sims)[:n_near]]
        rand = rng.choice(others, size=min(n_rand, len(others)), replace=False)
        for j in dict.fromkeys(list(true) + list(near) + list(rand)):
            rows.append((i, int(j)))
    idx = pd.DataFrame(rows, columns=["i", "j"])
    A = L.iloc[idx.i].add_prefix("a_").reset_index(drop=True); B = L.iloc[idx.j].add_prefix("b_").reset_index(drop=True)
    out = pd.concat([A, B], axis=1)
    out["label"] = (out.a_ean == out.b_ean).astype(int)
    out["qid"] = out.a_listing_id
    out["pair_type"] = "pool"
    return out


def recall_at_1(pool: pd.DataFrame, s: np.ndarray) -> float:
    d = pool.assign(s=s)
    top = d.loc[d.groupby("qid").s.idxmax()]
    return float(top.label.mean())


def run(pairs: pd.DataFrame, seed: int, embeddings: bool = True) -> dict:
    train, val, test = (pairs[pairs.split == k].reset_index(drop=True) for k in ("train", "val", "test"))
    L = listing_table(train)
    tfidf = TfidfScorer(L.name_normalized.tolist())
    emb = None
    if embeddings:
        try:
            emb = EmbeddingScorer()
        except Exception as e:  # noqa: BLE001
            print(f"embeddings unavailable ({type(e).__name__}: {e}); skipping")
    pool = retrieval_pool(test, tfidf, seed)

    def scorers(df):
        t = tfidf.score(df); e = emb.score(df) if emb else None
        return dict(rules=rules_score(df), fuzzy=fuzzy_score(df), tfidf=t, **({"embedding": e} if emb else {})), t, e

    sv, tv, ev = scorers(val); st, tt, et = scorers(test); sp, tp, ep = scorers(pool)
    fv, ft, fp = (pair_features(df, t, e) for df, t, e in ((val, tv, ev), (test, tt, et), (pool, tp, ep)))
    ftr_t = tfidf.score(train)  # vectoriser fitted on train names only (no labels used)
    ftr = pair_features(train, ftr_t, emb.score(train) if emb else None)
    for name, wp in (("classifier_no_price", False), ("classifier_with_price", True)):
        clf = Classifier(wp, seed).fit(ftr, train.label)
        sv[name], st[name], sp[name] = clf.score(fv), clf.score(ft), clf.score(fp)
    out = {}
    for name in st:
        thr = best_threshold(val.label.to_numpy(), sv[name])
        m = metrics(test, st[name], thr)
        m["recall_at_1"] = recall_at_1(pool, sp[name])
        out[name] = m
    out["_n"] = dict(train=len(train), val=len(val), test=len(test), test_pos=int(test.label.sum()),
                     pool_queries=int(pool.qid.nunique()), pool_rows=len(pool))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-embeddings", action="store_true")
    args = ap.parse_args()
    pairs = pd.read_parquet(PAIRS)
    check_no_leakage(pairs)
    res = run(pairs, seed=42, embeddings=not args.no_embeddings)
    RESULTS_JSON.parent.mkdir(exist_ok=True)
    RESULTS_JSON.write_text(json.dumps({"seed": 42, "protocol": "single split, see matching-results.md", "results": res}, indent=1, default=float))
    print(json.dumps(res, indent=1, default=float))
