"""Build the labelled product-pair set used to train and evaluate matching.

Ground truth: two listings from DIFFERENT chains with the same valid EAN are the same
product (label 1); two listings with different EANs are not (label 0). The EAN defines
the label, so it must never be used as a model feature.

Negatives:
  * random      - random cross-chain listings with different EANs
  * hard_sim    - most similar names (char-n-gram TF-IDF) with a different EAN

A brand-based hard negative is NOT built: brand exists only for REWE rows, so two
cross-chain listings never both have one (brands are not guessed from names).

Leakage control: every EAN is assigned to train / val / test (70/15/15, fixed seed) and the
assignment is stored in the `split` column. A pair is kept only if both listings belong to
EANs of the same split, so no listing and no EAN appears on two sides of the split.
Listings without a valid EAN have no ground truth and are not used here.

Run:  python -m app.ml.pairs   ->  ../datasets/processed/pairs.parquet
"""
from __future__ import annotations

import hashlib
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors

from app.ml.listings import load_all

SEED = 42
OUT = Path(__file__).resolve().parents[3] / "datasets" / "processed" / "pairs.parquet"
SPLIT_FRACS = (("train", 0.70), ("val", 0.15), ("test", 0.15))
COLS = ["listing_id", "chain", "name", "name_normalized", "brand", "ean", "category", "size_qty", "size_unit",
        "price", "price_date", "source", "sub_source"]


def assign_splits(eans: list[str], seed: int = SEED) -> dict[str, str]:
    """Deterministic split by EAN (hash-based: independent of row order)."""
    out = {}
    for e in eans:
        u = int(hashlib.sha256(f"{seed}:{e}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        acc = 0.0
        for name, frac in SPLIT_FRACS:
            acc += frac
            if u <= acc + 1e-12:
                out[e] = name
                break
        else:
            out[e] = SPLIT_FRACS[-1][0]
    return out


def _positives(d: pd.DataFrame) -> list[tuple[int, int]]:
    pairs = []
    for _, g in d.groupby("ean"):
        for (i, a), (j, b) in combinations(g.iterrows(), 2):
            if a.chain != b.chain:
                pairs.append((i, j))
    return pairs


def build_pairs(listings: pd.DataFrame, seed: int = SEED, n_random: int = 2, n_hard: int = 2) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    d = listings.dropna(subset=["ean"]).reset_index(drop=True)
    d["split"] = d.ean.map(assign_splits(sorted(d.ean.unique()), seed))
    rows: list[tuple[int, int, int, str]] = [(i, j, 1, "positive") for i, j in _positives(d)]
    n_pos = len(rows)

    chain = d.chain.to_numpy(); ean = d.ean.to_numpy()
    for split, idx in d.groupby("split").indices.items():
        idx = np.asarray(idx)
        # --- random negatives, anchored at listings that have a positive partner
        pos_idx = sorted({i for i, j, *_ in rows if d.split[i] == split} | {j for i, j, *_ in rows if d.split[j] == split})
        for i in pos_idx:
            for j in rng.choice(idx, size=min(len(idx), 30), replace=False):
                if chain[i] != chain[j] and ean[i] != ean[j]:
                    rows.append((i, int(j), 0, "random"))
                    if sum(1 for r in rows[-n_random:] if r[0] == i and r[3] == "random") >= n_random:
                        break
        # --- hard negatives
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 4), min_df=2)
        X = vec.fit_transform(d.name_normalized.to_numpy()[idx])
        k = min(15, len(idx))
        nn = NearestNeighbors(n_neighbors=k, metric="cosine").fit(X)
        pos_local = {int(np.where(idx == i)[0][0]): i for i in pos_idx}
        _, nbrs = nn.kneighbors(X[list(pos_local)])
        for loc, row in zip(pos_local, nbrs):
            i, got = pos_local[loc], 0
            for nloc in row:
                j = int(idx[nloc])
                if ean[i] != ean[j] and chain[i] != chain[j]:
                    rows.append((i, j, 0, "hard_sim")); got += 1
                    if got >= n_hard:
                        break

    p = pd.DataFrame(rows, columns=["i", "j", "label", "pair_type"]).drop_duplicates(["i", "j"])
    # canonical order so (a,b) and (b,a) are the same pair
    lo = np.minimum(p.i, p.j); hi = np.maximum(p.i, p.j)
    p["i"], p["j"] = lo, hi
    p = p.drop_duplicates(["i", "j"])
    # keep only pairs whose two EANs are in the same split (no cross-split pair)
    same = d.split.to_numpy()[p.i] == d.split.to_numpy()[p.j]
    p = p[same].reset_index(drop=True)
    a = d.loc[p.i, COLS].add_prefix("a_").reset_index(drop=True)
    b = d.loc[p.j, COLS].add_prefix("b_").reset_index(drop=True)
    out = pd.concat([p[["label", "pair_type"]], a, b], axis=1)
    out.insert(0, "split", d.split.to_numpy()[p.i])
    out.insert(0, "pair_id", range(len(out)))
    return out


def summary(pairs: pd.DataFrame) -> str:
    lines = [f"pairs: {len(pairs)}", "by split x label:", str(pairs.groupby(["split", "label"]).size().unstack(fill_value=0)),
             "by pair_type:", str(pairs.pair_type.value_counts())]
    cp = pairs.assign(cp=[" | ".join(sorted(t)) for t in zip(pairs.a_chain, pairs.b_chain)])
    lines += ["positives per chain pair (top 12):", str(cp[cp.label == 1].cp.value_counts().head(12))]
    lines.append(f"distinct EANs in positives: {pairs[pairs.label == 1].a_ean.nunique()}")
    return "\n".join(lines)


def check_no_leakage(pairs: pd.DataFrame) -> None:
    ids = {s: set(g.a_listing_id) | set(g.b_listing_id) for s, g in pairs.groupby("split")}
    eans = {s: set(g.a_ean) | set(g.b_ean) for s, g in pairs.groupby("split")}
    for x, y in combinations(ids, 2):
        assert not ids[x] & ids[y], f"listing shared by {x}/{y}"
        assert not eans[x] & eans[y], f"EAN shared by {x}/{y}"


if __name__ == "__main__":
    listings = load_all()
    pairs = build_pairs(listings)
    check_no_leakage(pairs)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pairs.to_parquet(OUT, index=False)
    print(summary(pairs)); print(f"saved {OUT}")
