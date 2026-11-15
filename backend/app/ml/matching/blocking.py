"""Candidate generation ("blocking"): which listing pairs are worth scoring.

A pair (i, j) of listings from DIFFERENT chains is a candidate if
  * they share a valid EAN (always kept), or
  * they share at least one RARE normalised token (document frequency <= RARE_DF), or
  * they are in the same category (categories are only comparable within one source, so this adds few pairs).
For the rare-token and category channels each listing keeps only its CAP most similar candidates
(character n-gram TF-IDF cosine), so the number of pairs stays linear in the number of listings.

`blocking_recall` measures, on EAN-defined true matches, how many the token/category channels keep WITHOUT the EAN
channel (the realistic case for listings that have no barcode).
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import CountVectorizer

RARE_DF = 150
CAP = 20
_TOK = re.compile(r"[a-z]{3,}")


def candidates(L: pd.DataFrame, tfidf, cap: int = CAP, rare_df: int = RARE_DF) -> pd.DataFrame:
    """L: one row per listing with columns chain, name_normalized, ean, category. Returns (i, j, channel) with i < j
    (row positions in L)."""
    n = len(L)
    X = tfidf.transform(L.name_normalized)               # L2-normalised rows
    chain = L.chain.to_numpy()
    cv = CountVectorizer(token_pattern=_TOK.pattern, binary=True, dtype=np.float32)
    T = cv.fit_transform(L.name_normalized).tocsc()
    df = np.asarray(T.sum(axis=0)).ravel()
    keep = np.where((df >= 2) & (df <= rare_df))[0]
    T = T[:, keep].tocsr()
    TT = T.T.tocsr()
    cat = L.category.fillna("").to_numpy()
    cat_members: dict[str, np.ndarray] = {c: np.where(cat == c)[0] for c in set(cat) if c}
    found: dict[tuple[int, int], set] = {}

    def add(i, js, ch):
        for j in js:
            key = (min(i, int(j)), max(i, int(j)))
            found.setdefault(key, set()).add(ch)

    for s in range(0, n, 1500):
        rows = np.arange(s, min(n, s + 1500))
        S = (T[rows] @ TT).tocsr()
        for r, i in enumerate(rows):
            cand = S.indices[S.indptr[r]:S.indptr[r + 1]]
            cand = cand[chain[cand] != chain[i]]
            if len(cand):
                sims = np.asarray((X[cand] @ X[i].T).todense()).ravel()
                add(i, cand[np.argsort(-sims)[:cap]], "token")
            if cat[i]:
                m = cat_members[cat[i]]
                m = m[chain[m] != chain[i]]
                if len(m):
                    sims = np.asarray((X[m] @ X[i].T).todense()).ravel()
                    add(i, m[np.argsort(-sims)[:cap]], "category")
    # EAN channel
    e = L.reset_index(drop=True).reset_index().dropna(subset=["ean"])
    for _, g in e.groupby("ean"):
        idx = g["index"].to_numpy()
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                if chain[idx[a]] != chain[idx[b]]:
                    add(int(idx[a]), [idx[b]], "ean")
    rows = [(i, j, "+".join(sorted(ch))) for (i, j), ch in found.items()]
    return pd.DataFrame(rows, columns=["i", "j", "channels"])


def true_pairs(L: pd.DataFrame) -> set[tuple[int, int]]:
    chain = L.chain.to_numpy()
    out = set()
    e = L.reset_index(drop=True).reset_index().dropna(subset=["ean"])
    for _, g in e.groupby("ean"):
        idx = g["index"].to_numpy()
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                if chain[idx[a]] != chain[idx[b]]:
                    out.add((int(min(idx[a], idx[b])), int(max(idx[a], idx[b]))))
    return out


def blocking_recall(cands: pd.DataFrame, truth: set) -> dict:
    nonean = cands[cands.channels.str.contains("token|category")]
    kept = set(zip(nonean.i, nonean.j))
    tok = set(zip(*(cands[cands.channels.str.contains("token")][["i", "j"]].to_numpy().T)))
    cat = set(zip(*(cands[cands.channels.str.contains("category")][["i", "j"]].to_numpy().T)))
    return dict(true_pairs=len(truth), candidate_pairs=len(cands), candidate_pairs_without_ean_channel=len(nonean),
                recall_token_or_category=len(truth & kept) / max(1, len(truth)),
                recall_token_only=len(truth & tok) / max(1, len(truth)),
                recall_category_only=len(truth & cat) / max(1, len(truth)))
