"""Evaluate parse_package_size on the hand-labelled sample (tests/data/size_sample.csv).

The 210 names were sampled at random per source (seed 7) and labelled by reading each name:
true_qty/true_unit hold the package size the NAME states (g / ml / piece), empty when the name
states no package size. Labels were assigned by the assistant, not independently double-checked:
treat accuracy as indicative and review the file if it matters.

Run: python -m app.ml.size_eval
"""
from pathlib import Path

import pandas as pd

from app.utils.units import parse_package_size

SAMPLE = Path(__file__).resolve().parents[2] / "tests" / "data" / "size_sample.csv"


def evaluate(df: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    df = pd.read_csv(SAMPLE) if df is None else df.copy()
    pred = [parse_package_size(n) for n in df.name]
    df["pred_qty"] = [p.quantity if p else None for p in pred]
    df["pred_unit"] = [p.base_unit if p else None for p in pred]
    has_true = df.true_qty.notna()
    has_pred = df.pred_qty.notna()
    same = has_true & has_pred & (df.true_qty - df.pred_qty).abs().lt(1e-6) & (df.true_unit == df.pred_unit)
    df["correct"] = same | (~has_true & ~has_pred)
    m = dict(n=len(df), accuracy=df.correct.mean(),
             wrong_value=int((has_true & has_pred & ~same).sum()),   # parsed, but wrong
             false_size=int((~has_true & has_pred).sum()),            # parsed where name states none
             missed=int((has_true & ~has_pred).sum()))                # size in name, parser found none
    return df, m


if __name__ == "__main__":
    df, m = evaluate()
    print(m)
    print(df.groupby("sub_source").correct.agg(["mean", "size"]))
    print(df[~df.correct][["sub_source", "name", "true_qty", "true_unit", "pred_qty", "pred_unit"]].to_string())
