"""Agreement between two labellers and label noise of the EAN ground truth.

Each labeller fills their OWN copy of handlabel_template.csv (columns `label` and `labeller`).
label: 1 = same product (same article, same size), 0 = not the same, ? = cannot tell (excluded).

Run:  python -m app.ml.labelling.agreement labeller_a.csv labeller_b.csv [--resolved resolved.csv]

Prints  * Cohen's kappa and raw agreement between the two labellers
        * label-noise rate: share of EAN-labelled pairs (strata A1/A2) where the human consensus
          differs from the EAN-derived label
and writes datasets/processed/handlabel_final.csv (agreed labels, plus labels from --resolved for
disagreements; columns pair_id,label) and handlabel_disagreements.csv.
"""
from __future__ import annotations

import argparse

import pandas as pd
from sklearn.metrics import cohen_kappa_score

from app.ml.labelling.export_template import KEY, OUT

VALID = {"0", "1"}


def read_labels(path: str) -> pd.Series:
    d = pd.read_csv(path, dtype=str, keep_default_na=False)
    lab = d.set_index("pair_id").label.str.strip()
    bad = lab[~lab.isin(VALID | {"", "?"})]
    if len(bad):
        raise SystemExit(f"{path}: labels must be 1, 0 or ? (blank = not labelled). Bad rows: {bad.to_dict()}")
    return lab


def compare(a: pd.Series, b: pd.Series) -> dict:
    both = pd.concat([a.rename("a"), b.rename("b")], axis=1)
    both = both[both.a.isin(VALID) & both.b.isin(VALID)]
    return dict(n_both=len(both), raw_agreement=float((both.a == both.b).mean()) if len(both) else float("nan"),
                kappa=float(cohen_kappa_score(both.a, both.b)) if both.a.nunique() > 1 or both.b.nunique() > 1 else float("nan"),
                table=both)


def label_noise(consensus: pd.Series, key: pd.DataFrame) -> dict:
    k = key.set_index("pair_id")
    k = k[k.ean_label.notna()]
    c = consensus.reindex(k.index).dropna().astype(int)
    k = k.loc[c.index]
    differs = c != k.ean_label.astype(int)
    out = dict(n_ean_labelled=len(c), noise_rate=float(differs.mean()) if len(c) else float("nan"))
    for v, name in ((1, "ean_says_same"), (0, "ean_says_different")):
        m = k.ean_label == v
        out[name] = dict(n=int(m.sum()), human_disagrees=int(differs[m].sum()))
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("labeller_a"); ap.add_argument("labeller_b")
    ap.add_argument("--resolved", help="CSV pair_id,label for pairs the labellers disagreed on (after discussion)")
    args = ap.parse_args(argv)
    a, b = read_labels(args.labeller_a), read_labels(args.labeller_b)
    r = compare(a, b)
    print(f"pairs labelled by both: {r['n_both']}  raw agreement: {r['raw_agreement']:.3f}  Cohen's kappa: {r['kappa']:.3f}")
    t = r["table"]
    agreed = t[t.a == t.b].a
    dis = t[t.a != t.b]
    dis.to_csv(OUT / "handlabel_disagreements.csv")
    consensus = agreed.copy()
    if args.resolved:
        res = pd.read_csv(args.resolved, dtype=str).set_index("pair_id").label
        consensus = pd.concat([consensus, res[res.isin(VALID)]])
    print(f"disagreements: {len(dis)} (listed in handlabel_disagreements.csv); final labels: {len(consensus)}")
    consensus.rename("label").to_csv(OUT / "handlabel_final.csv", index_label="pair_id")
    key = pd.read_parquet(KEY)
    n = label_noise(consensus, key)
    print(f"label noise of the EAN ground truth: {n['noise_rate']:.3f} on {n['n_ean_labelled']} EAN-labelled pairs")
    print(f"  EAN says same: {n['ean_says_same']}   EAN says different: {n['ean_says_different']}")


if __name__ == "__main__":
    main()
