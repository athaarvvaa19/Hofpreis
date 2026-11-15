"""Export the 200 pairs that two people label by hand.

Run:  python -m app.ml.labelling.export_template      (seed 42)

Writes
  datasets/processed/handlabel_template.csv   what labellers see: pair_id, both names, brands, sizes, chains,
                                               label (blank), labeller (blank). No EAN, no model score, no hint.
  datasets/processed/handlabel_pairs.parquet  the key: stratum, EAN-derived label (where one exists), model score,
                                               full listing fields. Do NOT show it to labellers before they finish.

Sampling (200 pairs, shuffled):
  A1  60  EAN-labelled pairs from the TEST split, balanced 30 same-EAN / 30 different-EAN, at least 20 of each
          without a REWE listing  -> measures the label noise of the EAN ground truth
  A2  25  EAN-labelled test pairs with a borderline model score (0.2-0.8)
  B  115  pairs with at least one listing WITHOUT a barcode (no EAN ground truth exists), taken from the
          nearest cross-chain names and kept only if the classifier score is borderline (0.15-0.85);
          at least 60 of them have no REWE listing
The model used for scoring is the classifier without price, fitted on train (seed 42). Listings whose EAN is in
the train split are never used in B, so no pair here was seen in training.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.preprocessing import normalize as l2

from app.ml.listings import load_all
from app.ml.matching.evaluate import PAIRS, Fitted
from app.ml.pairs import COLS, assign_splits
from app.utils.units import PackageSize

SEED = 42
OUT = PAIRS.parent
TEMPLATE, KEY = OUT / "handlabel_template.csv", OUT / "handlabel_pairs.parquet"


def make_pairs(L: pd.DataFrame, i: np.ndarray, j: np.ndarray) -> pd.DataFrame:
    a = L.iloc[i][COLS].add_prefix("a_").reset_index(drop=True)
    b = L.iloc[j][COLS].add_prefix("b_").reset_index(drop=True)
    return pd.concat([a, b], axis=1)


def size_text(q, u) -> str:
    return "" if pd.isna(q) else PackageSize(float(q), u).display


def build(seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    pairs = pd.read_parquet(PAIRS)
    fit = Fitted(pairs, seed)
    clf = fit.clfs["classifier_no_price"]

    def score(df):
        return clf.score(fit._features(df))

    # ---- A: EAN-labelled, test split ------------------------------------------------------------
    test = pairs[pairs.split == "test"].copy().reset_index(drop=True)
    test["score"] = score(test)
    test["no_rewe"] = (test.a_chain != "REWE") & (test.b_chain != "REWE")

    def pick(df, n, k_norewe):
        a = df[df.no_rewe]; b = df[~df.no_rewe]
        a = a.sample(min(len(a), k_norewe), random_state=seed)
        b = b.sample(min(len(b), n - len(a)), random_state=seed)
        return pd.concat([a, b])

    a1 = pd.concat([pick(test[test.label == 1], 30, 20), pick(test[test.label == 0], 30, 20)])
    rest = test.drop(a1.index)
    a2 = rest[(rest.score >= 0.2) & (rest.score <= 0.8)].sample(25, random_state=seed)
    A = pd.concat([a1.assign(stratum="A1_ean_random"), a2.assign(stratum="A2_ean_borderline")])
    A["ean_label"] = A.label.astype(int)
    A = A.drop(columns=["label", "pair_type", "split", "no_rewe", "pair_id"])

    # ---- B: no-barcode pairs ------------------------------------------------------------------
    L = load_all()
    split_of = assign_splits(sorted(L.ean.dropna().unique()), seed)
    allowed = (L.ean.isna() | (L.ean.map(split_of) != "train")).to_numpy()
    X = l2(fit.tfidf.vec.transform(L.name_normalized))
    q_idx = np.where(L.ean.isna().to_numpy())[0]
    chain = L.chain.to_numpy(); ctype = L.chain_type.to_numpy()
    cand: dict[tuple[int, int], None] = {}
    for s in range(0, len(q_idx), 500):
        q = q_idx[s:s + 500]
        sims = (X[q] @ X.T).toarray()
        sims[:, ~allowed] = -1
        for r, qi in enumerate(q):
            sims[r, chain == chain[qi]] = -1
            if ctype[qi] != "drugstore":
                sims[r, ctype == "drugstore"] = -1   # grocery names are not paired with drugstore items
            for j in np.argsort(-sims[r])[:3]:
                if sims[r, j] > 0.3:
                    cand[(min(qi, int(j)), max(qi, int(j)))] = None
    ii, jj = (np.array(v) for v in zip(*cand))
    B = make_pairs(L, ii, jj)
    B["score"] = score(B)
    B = B[(B.score >= 0.15) & (B.score <= 0.85)].drop_duplicates(["a_name", "b_name"]).copy()
    B["no_rewe"] = (B.a_chain != "REWE") & (B.b_chain != "REWE")
    nr = B[B.no_rewe]; rw = B[~B.no_rewe]
    B = pd.concat([nr.sample(min(60, len(nr)), random_state=seed), rw.sample(min(115 - min(60, len(nr)), len(rw)), random_state=seed)])
    B = B.head(115).assign(stratum="B_no_barcode_borderline", ean_label=np.nan).drop(columns=["no_rewe"])

    out = pd.concat([A, B], ignore_index=True)
    out = out.sample(frac=1, random_state=seed).reset_index(drop=True)
    out.insert(0, "pair_id", [f"P{n:03d}" for n in range(1, len(out) + 1)])
    # randomise which listing is shown first so position carries no information
    swap = rng.random(len(out)) < 0.5
    for c in COLS:
        a, b = out[f"a_{c}"].copy(), out[f"b_{c}"].copy()
        out.loc[swap, f"a_{c}"], out.loc[swap, f"b_{c}"] = b[swap], a[swap]
    return out


def write(out: pd.DataFrame) -> None:
    t = pd.DataFrame({
        "pair_id": out.pair_id,
        "a_chain": out.a_chain, "a_name": out.a_name, "a_brand": out.a_brand.where(out.a_brand.notna() & (out.a_brand.astype(str) != "None"), ""),
        "a_size": [size_text(q, u) for q, u in zip(out.a_size_qty, out.a_size_unit)],
        "b_chain": out.b_chain, "b_name": out.b_name, "b_brand": out.b_brand.where(out.b_brand.notna() & (out.b_brand.astype(str) != "None"), ""),
        "b_size": [size_text(q, u) for q, u in zip(out.b_size_qty, out.b_size_unit)],
        "label": "", "labeller": "",
    })
    OUT.mkdir(parents=True, exist_ok=True)
    t.to_csv(TEMPLATE, index=False)
    out.to_parquet(KEY, index=False)


if __name__ == "__main__":
    out = build()
    write(out)
    print(out.stratum.value_counts().to_string())
    print("pairs with no REWE listing:", int(((out.a_chain != "REWE") & (out.b_chain != "REWE")).sum()),
          "| pairs with a listing without barcode:", int((out.a_ean.isna() | out.b_ean.isna()).sum()))
    print("EAN-derived labels in the sample:", out.ean_label.value_counts().to_dict())
    print(f"model score range (classifier, no price): {out.score.min():.2f} .. {out.score.max():.2f}")
    print("written:", TEMPLATE, KEY)
