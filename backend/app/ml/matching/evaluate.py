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
RESULTS_JSON = Path(__file__).resolve().parents[4] / "documentation" / "matching-results-seeds.json"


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


class Fitted:
    """All five approaches fitted on the TRAIN split; thresholds tuned on VAL. score(df) -> {name: scores}."""

    def __init__(self, pairs: pd.DataFrame, seed: int, embeddings: bool = True):
        self.train, self.val = (pairs[pairs.split == k].reset_index(drop=True) for k in ("train", "val"))
        self.tfidf = TfidfScorer(listing_table(self.train).name_normalized.tolist())
        self.emb = None
        if embeddings:
            try:
                self.emb = EmbeddingScorer()
            except Exception as e:  # noqa: BLE001
                print(f"embeddings unavailable ({type(e).__name__}: {e}); skipping")
        self.features_train = self._features(self.train)
        self.clfs = {"classifier_no_price": Classifier(False, seed).fit(self.features_train, self.train.label),
                     "classifier_with_price": Classifier(True, seed).fit(self.features_train, self.train.label)}
        sv = self.score(self.val)
        self.thresholds = {k: best_threshold(self.val.label.to_numpy(), v) for k, v in sv.items()}

    def _features(self, df: pd.DataFrame) -> pd.DataFrame:
        return pair_features(df, self.tfidf.score(df), self.emb.score(df) if self.emb else None)

    def score(self, df: pd.DataFrame, feats: pd.DataFrame | None = None) -> dict[str, np.ndarray]:
        feats = self._features(df) if feats is None else feats
        out = dict(rules=rules_score(df), fuzzy=fuzzy_score(df), tfidf=feats.tfidf_cos.to_numpy())
        if self.emb:
            out["embedding"] = feats.emb_cos.to_numpy()
        for k, c in getattr(self, "clfs", {}).items():
            out[k] = c.score(feats)
        return out


def error_examples(test: pd.DataFrame, feats: pd.DataFrame, s: np.ndarray, thr: float, k: int = 5) -> dict:
    """Highest-scored wrong matches and lowest-scored missed matches, with the pair's features."""
    cols = ["a_chain", "a_name", "a_size_qty", "a_size_unit", "b_chain", "b_name", "b_size_qty", "b_size_unit", "pair_type"]
    d = test[cols].reset_index(drop=True).assign(score=s, label=test.label.to_numpy())
    f = feats[["fz_token_set", "tfidf_cos", "emb_cos", "brand_match", "size_ratio", "num_jaccard", "pct_equal", "first_token_eq"]]
    # one example per distinct name pair (the same names recur across chains)
    fp = d[(d.label == 0) & (d.score >= thr)].sort_values("score", ascending=False).drop_duplicates(["a_name", "b_name"]).head(k)
    fn = d[(d.label == 1) & (d.score < thr)].sort_values("score").drop_duplicates(["a_name", "b_name"]).head(k)
    rec = lambda x: [{**r, **{c: (None if pd.isna(f.loc[i, c]) else round(float(f.loc[i, c]), 3)) for c in f.columns}} for i, r in x.to_dict("index").items()]  # noqa: E731
    return {"false_matches": rec(fp), "missed_matches": rec(fn)}


def run(pairs: pd.DataFrame, seed: int, embeddings: bool = True, with_errors: bool = False) -> dict:
    fit = Fitted(pairs, seed, embeddings)
    test = pairs[pairs.split == "test"].reset_index(drop=True)
    pool = retrieval_pool(test, fit.tfidf, seed)
    ftest = fit._features(test)
    st = fit.score(test, ftest); sp = fit.score(pool)
    out = {}
    for name in st:
        m = metrics(test, st[name], fit.thresholds[name])
        m["recall_at_1"] = recall_at_1(pool, sp[name])
        out[name] = m
    out["_n"] = dict(train=len(fit.train), val=len(fit.val), test=len(test), test_pos=int(test.label.sum()),
                     pool_queries=int(pool.qid.nunique()), pool_rows=len(pool))
    if with_errors:
        out["_errors"] = error_examples(test, ftest, st["classifier_no_price"], fit.thresholds["classifier_no_price"])
    return out


def run_seeds(seeds: list[int], embeddings: bool = True) -> dict:
    """Different seed = different EAN split, different negatives, different classifier init."""
    listings = load_all()
    per_seed = {}
    for sd in seeds:
        pairs = build_pairs(listings, seed=sd)
        check_no_leakage(pairs)
        per_seed[sd] = run(pairs, sd, embeddings, with_errors=(sd == seeds[0]))
        print(f"seed {sd} done", flush=True)
    names = [k for k in per_seed[seeds[0]] if not k.startswith("_")]
    keys = ["precision", "recall", "f1", "pr_auc", "recall_at_1", "hard_neg_false_match"]
    agg = {n: {k: dict(mean=float(np.mean([per_seed[s][n][k] for s in seeds])),
                       std=float(np.std([per_seed[s][n][k] for s in seeds], ddof=1))) for k in keys} for n in names}
    return dict(seeds=seeds, aggregate=agg, per_seed={str(s): {k: v for k, v in r.items() if k != "_errors"} for s, r in per_seed.items()},
                errors_seed=seeds[0], errors=per_seed[seeds[0]].get("_errors"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-embeddings", action="store_true")
    ap.add_argument("--out", default=str(RESULTS_JSON), help="where --seeds writes its JSON")
    ap.add_argument("--seeds", type=int, nargs="*", default=None, help="e.g. --seeds 42 43 44 45 46 (default: single run on the saved pairs file)")
    args = ap.parse_args()
    if args.seeds:
        res = run_seeds(args.seeds, embeddings=not args.no_embeddings)
        Path(args.out).write_text(json.dumps(res, indent=1, default=float))
        print(json.dumps(res["aggregate"], indent=1))
    else:
        pairs = pd.read_parquet(PAIRS)
        check_no_leakage(pairs)
        res = run(pairs, seed=42, embeddings=not args.no_embeddings)
        print(json.dumps(res, indent=1, default=float))
