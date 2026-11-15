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


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--no-embeddings", action="store_true")
    args = ap.parse_args()
    key = pd.read_parquet(KEY).set_index("pair_id")
    final = pd.read_csv(OUT / "handlabel_final.csv", dtype=str).set_index("pair_id").label.astype(int)
    d = key.loc[final.index].assign(label=final, pair_type="hand").reset_index()
    fit = Fitted(pd.read_parquet(PAIRS), 42, embeddings=not args.no_embeddings)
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
