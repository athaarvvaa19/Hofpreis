"""Window counts, flag statistics and the z-score / robust / Isolation Forest comparison for Sprint 3.

Run:  python -m app.ml.flags_report      -> documentation/flags-report.json and datasets/processed/flags_sample30.csv
"""
from __future__ import annotations

import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sqlalchemy import text

from app.database.connection import SessionLocal, engine
from app.services import flags as F

DOC = Path(__file__).resolve().parents[3] / "documentation"
SAMPLE = Path(__file__).resolve().parents[3] / "datasets" / "processed" / "flags_sample30_v2.csv"


def latest_rows() -> pd.DataFrame:
    return pd.read_sql(text("""
        select p.id, c.name chain, p.name, p.product_group_id gid, p.match_level, po.price, po.unit_price, po.unit_price_unit unit,
               po.observation_date d, po.is_promotion promo, po.source_detail src, po.region
        from products p join chains c on c.id=p.chain_id
        join lateral (select * from price_observations o where o.product_id=p.id order by observation_date desc nulls last, id desc limit 1) po on true"""), engine)


def window_counts(df: pd.DataFrame, ref) -> dict:
    cur0, base0 = ref - timedelta(days=F.CURRENT_DAYS), F.months_before(ref, F.BASELINE_MONTHS)
    cls = np.where(df.d >= cur0, "current", np.where(df.d >= base0, "baseline_only", "older_than_24_months"))
    df = df.assign(window=cls)
    listings = df.groupby(["src", "window"]).size().unstack(fill_value=0)
    groups = df[df.gid.notna()].groupby(["src", "window"]).gid.nunique().unstack(fill_value=0)
    return dict(reference_date=str(ref), current_from=str(cur0), baseline_from=str(base0),
                listings_by_source=listings.to_dict("index"), groups_with_a_listing_in_window_by_source=groups.to_dict("index"),
                promotions=int(df.promo.sum()))


def main() -> dict:
    db = SessionLocal()
    try:
        ref = F.reference_date(db)
        df = latest_rows()
        out = dict(flag_version=F.FLAG_VERSION, windows=window_counts(df, ref), listings=len(df))
        # --- flags for every listing with a current, non-promotion unit price in a group ---------------------------
        cache: dict = {}
        rows = []
        for r in df[df.gid.notna() & df.unit_price.notna() & ~df.promo].itertuples():
            class P: pass
            p = P(); p.observation_date, p.is_promotion, p.unit_price, p.unit_price_unit = r.d, r.promo, r.unit_price, r.unit
            f = F.flags_for(db, r.id, int(r.gid), p, ref, cache, r.match_level)
            rows.append(dict(id=r.id, chain=r.chain, name=r.name, group=int(r.gid), src=r.src, d=r.d, unit_price=r.unit_price, unit=r.unit,
                             status=f.status, current=f.current, z=f.z, rz=f.robust_z, pct=f.percentile, n=f.baseline_n,
                             median=f.baseline_median, badges=f.badges))
        R = pd.DataFrame(rows)
        out["listings_with_unit_price_in_group"] = len(R)
        out["status_counts"] = R.status.value_counts().to_dict()
        ok = R[(R.status == "ok")].copy()
        out["listings_with_baseline"] = len(ok); out["groups_with_baseline"] = int(ok.group.nunique())
        out["baseline_by_source"] = ok.groupby("src").agg(listings=("id", "size"), current=("current", "sum")).to_dict("index")
        cur = ok[ok.current].copy()
        out["current_with_baseline"] = len(cur)
        out["badge_counts_current"] = dict(Counter(b for bs in cur.badges for b in bs))
        out["historical_with_baseline"] = int((~ok.current).sum())
        # --- three methods on current listings -----------------------------------------------------------------
        cur["z_flag"] = cur.z.map(lambda z: "low" if (z is not None and not np.isnan(z) and z <= -2.0) else ("high" if (z is not None and not np.isnan(z) and z >= 2.0) else ""))
        cur["robust_flag"] = [("low" if "possible_deal" in b else "high" if "unusually_high" in b else "suspect" if "suspect_price" in b else "") for b in cur.badges]
        X = np.column_stack([np.log(cur.unit_price / cur["median"]), np.log(cur["median"])]) if len(cur) else np.zeros((0, 2))
        if len(cur) >= 20:
            iso = IsolationForest(n_estimators=200, contamination=0.05, random_state=42).fit(X)
            anomal = iso.predict(X) == -1
            ratio = X[:, 0]
            cur["iforest_flag"] = np.where(anomal, np.where(ratio < 0, "low", "high"), "")
        else:
            cur["iforest_flag"] = ""
        flagged = cur[(cur.z_flag != "") | (cur.robust_flag != "") | (cur.iforest_flag != "")]
        out["flagged_any_method"] = len(flagged)
        out["flag_counts_by_method"] = {m: int((cur[m] != "").sum()) for m in ("z_flag", "robust_flag", "iforest_flag")}
        out["agreement"] = {"all_three": int(((cur.z_flag != "") & (cur.robust_flag != "") & (cur.iforest_flag != "")).sum()),
                            "z_and_robust": int(((cur.z_flag != "") & (cur.robust_flag != "")).sum()),
                            "robust_and_iforest": int(((cur.robust_flag != "") & (cur.iforest_flag != "")).sum()),
                            "z_and_iforest": int(((cur.z_flag != "") & (cur.iforest_flag != "")).sum()),
                            "only_z": int(((cur.z_flag != "") & (cur.robust_flag == "") & (cur.iforest_flag == "")).sum()),
                            "only_robust": int(((cur.z_flag == "") & (cur.robust_flag != "") & (cur.iforest_flag == "")).sum()),
                            "only_iforest": int(((cur.z_flag == "") & (cur.robust_flag == "") & (cur.iforest_flag != "")).sum())}
        v1 = DOC / "flags-sample30-v1.csv"
        used = set(pd.read_csv(v1).id) if v1.exists() else set()           # the v1 sample is excluded: this is a fresh draw
        pool = flagged[~flagged.id.isin(used)]
        out["flagged_excluded_because_in_v1_sample"] = int(flagged.id.isin(used).sum())
        smp = pool.sample(min(30, len(pool)), random_state=43).copy()
        # context for the hand check: the other listings of the group
        ctx = {}
        for g in smp.group.unique():
            m = df[(df.gid == g) & df.unit_price.notna() & ~df.promo & (df.unit == smp[smp.group == g].unit.iloc[0])]
            ctx[g] = "; ".join(f"{r.chain}: {r.name[:40]} {r.unit_price:.2f}/{r.unit}" for r in m.head(8).itertuples())
        smp["group_context"] = smp.group.map(ctx)
        smp["verdict"] = ""     # filled by hand: catch / false_alarm
        smp[["id", "chain", "name", "d", "unit_price", "unit", "median", "n", "z", "rz", "pct", "z_flag", "robust_flag", "iforest_flag", "group_context", "verdict"]].to_csv(SAMPLE, index=False)
        out["sample_file"] = str(SAMPLE)
    finally:
        db.close()
    old = DOC / "flags-report.json"
    if old.exists() and "hand_check_30_v2" in json.loads(old.read_text()):   # keep the hand-check verdicts (documentation/flags-sample30-v2.csv)
        out["hand_check_30_v2"] = json.loads(old.read_text())["hand_check_30_v2"]
    (DOC / "flags-report.json").write_text(json.dumps(out, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
