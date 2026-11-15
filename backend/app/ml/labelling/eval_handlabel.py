"""Evaluate the matching approaches on the hand-labelled pairs (needs handlabel_final.csv from agreement.py).

Models are fitted exactly as in evaluate.py (train split, seed 42; thresholds tuned on val), then scored on the
hand-labelled pairs. Reported overall and for the subsets that the EAN test split cannot cover:
pairs with a listing without barcode, and pairs without a REWE listing.

Run:  python -m app.ml.labelling.eval_handlabel [--no-embeddings]
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from app.ml.labelling.export_template import KEY, OUT
from app.ml.matching.evaluate import PAIRS, Fitted, metrics


def training_overlap(d: pd.DataFrame, pairs: pd.DataFrame) -> np.ndarray:
    """True for hand-labelled pairs in which a listing is in the CURRENT training split (same chain+name, or same EAN).

    The hand-label sample was drawn before the pair set was rebuilt (chains whitelist), so listing ids in the key are
    stale; listings are matched by (chain, normalised name) and by EAN instead. Such pairs must not be used to evaluate.
    """
    tr = pairs[pairs.split == "train"]
    names = set(zip(tr.a_chain, tr.a_name_normalized)) | set(zip(tr.b_chain, tr.b_name_normalized))
    eans = set(tr.a_ean) | set(tr.b_ean)
    def hit(side):
        return np.array([(c, n) in names or (isinstance(e, str) and e in eans)
                         for c, n, e in zip(d[f"{side}_chain"], d[f"{side}_name_normalized"], d[f"{side}_ean"])])
    return hit("a") | hit("b")


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--no-embeddings", action="store_true")
    args = ap.parse_args()
    key = pd.read_parquet(KEY).set_index("pair_id")
    final = pd.read_csv(OUT / "handlabel_final.csv", dtype=str).set_index("pair_id").label.astype(int)
    d = key.loc[final.index].assign(label=final, pair_type="hand").reset_index()
    pairs = pd.read_parquet(PAIRS)
    leak = training_overlap(d, pairs)
    print(f"hand-labelled pairs with a listing in the current training split: {int(leak.sum())} of {len(d)} -> excluded from evaluation")
    d = d[~leak].reset_index(drop=True)
    fit = Fitted(pairs, 42, embeddings=not args.no_embeddings)
    s = fit.score(d)
    subsets = {"all": np.ones(len(d), bool),
               "no-barcode pairs": (d.a_ean.isna() | d.b_ean.isna()).to_numpy(),
               "no REWE listing": ((d.a_chain != "REWE") & (d.b_chain != "REWE")).to_numpy()}
    rows = []
    for sub, m in subsets.items():
        if m.sum() < 5 or d.label[m].nunique() < 2:
            continue
        for name, sc in s.items():
            r = metrics(d[m], sc[m], fit.thresholds[name])
            rows.append(dict(subset=sub, n=int(m.sum()), positives=int(d.label[m].sum()), approach=name,
                             precision=r["precision"], recall=r["recall"], f1=r["f1"], pr_auc=r["pr_auc"]))
    res = pd.DataFrame(rows)
    print(res.round(3).to_string(index=False))
    res.to_csv(OUT / "handlabel_results.csv", index=False)


if __name__ == "__main__":
    main()
