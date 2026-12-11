"""Sprint 4 evaluation of the product matching (no hand labels: every label here comes from barcodes).

    python -m app.ml.sprint4_eval            # needs the dataset CSVs; part F also needs the imported database
    python -m app.ml.sprint4_eval --no-system   # skip part F (no database needed)

Writes documentation/sprint-4-results.json and documentation/sprint-4-results.md.

Ground truth: two listings at different chains with the same valid EAN are the same product, different EANs are not.
The team decided not to hand-label pairs, so this is the only ground truth. Its known weaknesses (the same product under
two barcodes, re-coded EANs, mostly REWE-involving positives) are written into the report next to the numbers.

Parts
  A  pair-level metrics, 5 seeds (each seed = different split by EAN, negatives and model init): rules, fuzzy,
     TF-IDF, gradient-boosted classifier (no price). Thresholds tuned on val, metrics on test.
  B  significance: paired bootstrap of the F1 difference classifier - baseline on the pooled test predictions of
     all seeds, and McNemar's test on the same predictions.
  C  error analysis by subgroup (pooled test predictions): pair type, size information, first word, REWE involvement,
     name length, identical names.
  D  error causes: rule-based buckets for every false match / missed match of the classifier (pooled), not hand-read.
  E  feature importance (permutation, average precision) and a threshold sweep for the seed-42 classifier.
  F  end-to-end ("system") evaluation: the app's whole pipeline (blocking -> scores -> levels -> grouping with conflict
     checks) is run with the barcodes of all test-split EANs hidden, once with the persisted classifier and once each
     with fuzzy and TF-IDF scores in its place (cut-offs for the baselines tuned on val with the same rules). Measures
     whether listings that share a hidden barcode end up in the same group, and how often links are wrong.
"""
from __future__ import annotations

import argparse
import json
import warnings
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, precision_recall_fscore_support

from app.ml.listings import load_all
from app.ml.matching.evaluate import PAIRS, Fitted, best_threshold, metrics
from app.ml.pairs import assign_splits, build_pairs, check_no_leakage

warnings.filterwarnings("ignore", category=UserWarning)

DOC = Path(__file__).resolve().parents[3] / "documentation"
OUT_JSON, OUT_MD = DOC / "sprint-4-results.json", DOC / "sprint-4-results.md"
POOLED = Path(__file__).resolve().parents[3] / "datasets" / "processed" / "sprint4_pooled_predictions.parquet"
SEEDS = [42, 43, 44, 45, 46]
APPROACHES = ["rules", "fuzzy", "tfidf", "classifier_no_price"]
LABEL = {"rules": "rules (name / size + tokens)", "fuzzy": "fuzzy (token_set_ratio)", "tfidf": "TF-IDF char n-grams",
         "classifier_no_price": "**gradient-boosted classifier, no price (app model)**"}
CORE = {"exact", "same_product_size_unknown", "same_variant_other_size"}


def prf(y, pred) -> dict:
    p, r, f, _ = precision_recall_fscore_support(y, pred, average="binary", zero_division=0)
    return dict(precision=float(p), recall=float(r), f1=float(f))


# --------------------------------------------------------------------------------------------- A: 5 seeds
def pair_level(listings: pd.DataFrame, seeds: list[int]) -> tuple[dict, pd.DataFrame, dict]:
    per_seed, pooled = {}, []
    keep = {}
    for sd in seeds:
        pairs = build_pairs(listings, seed=sd)
        check_no_leakage(pairs)
        fit = Fitted(pairs, sd, embeddings=False)
        test = pairs[pairs.split == "test"].reset_index(drop=True)
        ft = fit._features(test)
        st = fit.score(test, ft)
        per_seed[sd] = {n: metrics(test, st[n], fit.thresholds[n]) for n in APPROACHES}
        d = test[["pair_id", "split", "label", "pair_type", "a_chain", "b_chain", "a_name", "b_name", "a_name_normalized",
                  "b_name_normalized", "a_size_qty", "a_size_unit", "b_size_qty", "b_size_unit"]].copy()
        d["seed"] = sd
        for n in APPROACHES:
            d[f"s_{n}"] = st[n]; d[f"p_{n}"] = st[n] >= fit.thresholds[n]
        for c in ["fz_token_set", "jaccard", "first_token_eq", "num_jaccard", "size_ratio"]:
            d[c] = ft[c].to_numpy()
        pooled.append(d)
        if sd == 42:
            keep = dict(fit=fit, test=test, feats=ft, scores=st)
        print(f"  seed {sd}: " + ", ".join(f"{n} F1 {per_seed[sd][n]['f1']:.3f}" for n in APPROACHES), flush=True)
    keys = ["precision", "recall", "f1", "pr_auc", "hard_neg_false_match"]
    agg = {n: {k: dict(mean=float(np.mean([per_seed[s][n][k] for s in seeds])), std=float(np.std([per_seed[s][n][k] for s in seeds], ddof=1)))
               for k in keys} for n in APPROACHES}
    return dict(seeds=seeds, aggregate=agg, per_seed={str(s): v for s, v in per_seed.items()}), pd.concat(pooled, ignore_index=True), keep


# --------------------------------------------------------------------------------------------- B: significance
def _f1(y, p):
    tp = (y & p).sum(); fp = (~y & p).sum(); fn = (y & ~p).sum()
    return 2 * tp / max(1, 2 * tp + fp + fn)


def significance(P: pd.DataFrame, n_boot: int = 2000, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    y = P.label.to_numpy().astype(bool)
    out = {}
    m = P.p_classifier_no_price.to_numpy()
    idx = rng.integers(0, len(P), size=(n_boot, len(P)))
    for base in ["rules", "fuzzy", "tfidf"]:
        b = P[f"p_{base}"].to_numpy()
        diffs = np.array([_f1(y[i], m[i]) - _f1(y[i], b[i]) for i in idx])
        cm, cb = (m == y), (b == y)
        n01, n10 = int((cm & ~cb).sum()), int((~cm & cb).sum())   # classifier right / baseline wrong, and vice versa
        # McNemar with continuity correction; chi2 with 1 dof -> p via survival function
        chi2 = (abs(n01 - n10) - 1) ** 2 / max(1, n01 + n10)
        from scipy.stats import chi2 as _chi2
        out[base] = dict(delta_f1=float(_f1(y, m) - _f1(y, b)), ci95=[float(np.quantile(diffs, 0.025)), float(np.quantile(diffs, 0.975))],
                         share_boot_positive=float((diffs > 0).mean()), mcnemar_classifier_only_right=n01, mcnemar_baseline_only_right=n10,
                         mcnemar_p=float(_chi2.sf(chi2, 1)))
    return dict(n_pairs=int(len(P)), n_boot=n_boot, vs=out)


# --------------------------------------------------------------------------------------------- C: subgroups
def subgroups(P: pd.DataFrame) -> list[dict]:
    both = P.a_size_qty.notna() & P.b_size_qty.notna() & (P.a_size_unit == P.b_size_unit)
    equal = both & (P.a_size_qty == P.b_size_qty)
    ntok = P[["a_name_normalized", "b_name_normalized"]].apply(lambda r: min(len(r.iloc[0].split()), len(r.iloc[1].split())), axis=1)
    groups = {
        "sizes: both known, equal": equal, "sizes: both known, different": both & ~equal, "sizes: at least one unknown": ~both,
        "same first word": P.first_token_eq == 1, "different first word": P.first_token_eq != 1,
        "REWE involved": (P.a_chain == "REWE") | (P.b_chain == "REWE"), "no REWE (other chains only)": (P.a_chain != "REWE") & (P.b_chain != "REWE"),
        "short names (≤ 3 words)": ntok <= 3, "longer names (4+ words)": ntok > 3,
        "identical normalised names": P.a_name_normalized == P.b_name_normalized,
    }
    rows = []
    y = P.label.to_numpy().astype(bool)
    for g, mask in groups.items():
        mask = mask.to_numpy()
        r = dict(group=g, pairs=int(mask.sum()), positives=int(y[mask].sum()))
        for n in ["fuzzy", "tfidf", "classifier_no_price"]:
            r[n] = prf(y[mask], P[f"p_{n}"].to_numpy()[mask])
            neg = mask & ~y
            r[n]["false_match_rate"] = float(P[f"p_{n}"].to_numpy()[neg].mean()) if neg.any() else None
        rows.append(r)
    for t in ["positive", "hard_sim", "random"]:
        mask = (P.pair_type == t).to_numpy()
        r = dict(group=f"pair type: {t}", pairs=int(mask.sum()), positives=int(y[mask].sum()))
        for n in ["fuzzy", "tfidf", "classifier_no_price"]:
            pr = P[f"p_{n}"].to_numpy()[mask]
            r[n] = {"recall" if t == "positive" else "false_match_rate": float(pr.mean())}
        rows.append(r)
    return rows


# --------------------------------------------------------------------------------------------- D: error causes
def error_causes(P: pd.DataFrame) -> dict:
    from app.ml.matching.build_groups import variant_numbers
    pr = P.p_classifier_no_price.to_numpy(); y = P.label.to_numpy().astype(bool)
    size_missing = (P.a_size_qty.isna() | P.b_size_qty.isna()).to_numpy()
    size_diff = (P.a_size_qty.notna() & P.b_size_qty.notna() & ((P.a_size_unit != P.b_size_unit) | (P.a_size_qty != P.b_size_qty))).to_numpy()
    ident = (P.a_name_normalized == P.b_name_normalized).to_numpy()
    tset1 = (P.fz_token_set >= 0.999).to_numpy()
    first_diff = (P.first_token_eq != 1).to_numpy()
    low = (P.fz_token_set < 0.6).to_numpy()
    va, vb = [variant_numbers(n) for n in P.a_name], [variant_numbers(n) for n in P.b_name]
    nums = np.array([bool(x and z and x != z) for x, z in zip(va, vb)])     # non-size numbers on both sides that differ
    fp, fn = pr & ~y, ~pr & y

    def bucket(mask, defs, ref):
        """ref: the pairs the errors come from (negatives for false matches, positives for missed matches)."""
        n = int(mask.sum())
        return dict(n=n, causes={k: dict(n=int((mask & v).sum()), share=float((mask & v).sum() / max(1, n)), base_rate=float(v[ref].mean()),
                                         lift=float(((mask & v).sum() / max(1, n)) / max(1e-9, v[ref].mean()))) for k, v in defs.items()})

    return dict(
        false_matches=bucket(fp, {"identical normalised names (no feature can separate them)": ident,
                                  "one name's words contained in the other's (token_set = 1), e.g. brand on one side only": tset1 & ~ident,
                                  "size unknown on at least one side": size_missing, "sizes known and different": size_diff,
                                  "non-size numbers in both names disagree (variant, e.g. diaper size, flour type)": nums}, ~y),
        missed_matches=bucket(fn, {"low word overlap (token_set < 0.6): other language, missing brand, retailer wording": low,
                                   "different first word (brand on one side only, or reordered)": first_diff,
                                   "size unknown on at least one side": size_missing,
                                   "sizes parsed as different (multipack vs unit, rounding)": size_diff,
                                   "non-size numbers in both names disagree": nums}, y),
        note="Buckets overlap (a pair can be in several). Computed by rules over all pooled test errors, not by reading them. "
             "'Base rate' is how common the condition is among all negative pairs (for false matches) or all positive pairs (for missed matches); "
             "'lift' = share among errors / base rate: a cause matters when its lift is well above 1.")


def error_examples(P: pd.DataFrame, k: int = 6) -> dict:
    d = P[P.seed == 42]
    cols = ["a_chain", "a_name", "b_chain", "b_name", "s_classifier_no_price", "s_fuzzy", "fz_token_set"]
    fp = d[d.p_classifier_no_price & (d.label == 0)].sort_values("s_classifier_no_price", ascending=False).drop_duplicates(["a_name", "b_name"]).head(k)
    fn = d[~d.p_classifier_no_price & (d.label == 1)].sort_values("s_classifier_no_price").drop_duplicates(["a_name", "b_name"]).head(k)
    # where the classifier fixes the fuzzy baseline, and the other way round
    fixed = d[(d.p_classifier_no_price == d.label.astype(bool)) & (d.p_fuzzy != d.label.astype(bool))].sort_values("s_fuzzy", ascending=False).drop_duplicates(["a_name", "b_name"]).head(k)
    broke = d[(d.p_classifier_no_price != d.label.astype(bool)) & (d.p_fuzzy == d.label.astype(bool))].drop_duplicates(["a_name", "b_name"]).head(k)
    rec = lambda x: x[cols + ["label"]].round(3).to_dict("records")  # noqa: E731
    return dict(false_matches=rec(fp), missed_matches=rec(fn), classifier_right_fuzzy_wrong=rec(fixed), classifier_wrong_fuzzy_right=rec(broke))


# --------------------------------------------------------------------------------------------- E: importance, sweep
def importance_and_sweep(keep: dict) -> dict:
    fit, test, ft = keep["fit"], keep["test"], keep["feats"]
    clf = fit.clfs["classifier_no_price"]
    X, y = ft[clf.cols], test.label.to_numpy()
    pi = permutation_importance(clf.model, X, y, scoring="average_precision", n_repeats=10, random_state=42)
    imp = sorted(({"feature": c, "drop_in_pr_auc": float(m), "std": float(s)} for c, m, s in zip(clf.cols, pi.importances_mean, pi.importances_std)),
                 key=lambda r: -r["drop_in_pr_auc"])
    s = keep["scores"]["classifier_no_price"]
    sweep = []
    for t in [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95]:
        r = prf(y, s >= t); r.update(threshold=t, predicted_matches=int((s >= t).sum())); sweep.append(r)
    return dict(permutation_importance=imp, threshold_sweep=sweep, val_threshold=fit.thresholds["classifier_no_price"])


# --------------------------------------------------------------------------------------------- F: system level
def _calibrate(val: pd.DataFrame, s: np.ndarray, target: float = 0.95) -> dict:
    """Same rules as predict.calibrate, for any score: t_lo = F1-optimal on val, t_hi = lowest score with precision >= target
    on >= 30 val pairs with equal known sizes (falls back to 1.0 = identical only)."""
    y = val.label.to_numpy()
    equal = (val.a_size_qty.notna() & val.b_size_qty.notna() & (val.a_size_unit == val.b_size_unit) & (val.a_size_qty == val.b_size_qty)).to_numpy()
    t_hi = None
    for t in np.unique(np.round(s[equal], 4)):
        sel = equal & (s >= t)
        if sel.sum() >= 30 and y[sel].mean() >= target:
            t_hi = float(t); break
    t_lo = best_threshold(y, s)
    return dict(t_hi=t_hi if t_hi is not None else 1.0, t_lo=min(t_lo, t_hi if t_hi is not None else 1.0))


def system_level(seed: int = 42) -> dict:
    from app.ml.matching import blocking, build_groups, predict, taxonomy

    bundle = predict.load(); tf = bundle["tfidf"]

    def fuzzy_scorer(a, b, counterfactual_size=False):
        return np.array([fuzz.token_set_ratio(x, y) / 100 for x, y in zip(a.name_normalized, b.name_normalized)])

    def tfidf_scorer(a, b, counterfactual_size=False):
        return np.asarray(tf.transform(a.name_normalized).multiply(tf.transform(b.name_normalized)).sum(axis=1)).ravel()

    pairs = pd.read_parquet(PAIRS)
    val = pairs[pairs.split == "val"].reset_index(drop=True)
    cuts = {"classifier_no_price": bundle["meta"]["cutoffs"],
            "fuzzy": _calibrate(val, fuzzy_scorer(val.rename(columns={"a_name_normalized": "name_normalized"}), val.rename(columns={"b_name_normalized": "name_normalized"}))),
            "tfidf": _calibrate(val, tfidf_scorer(val.rename(columns={"a_name_normalized": "name_normalized"}), val.rename(columns={"b_name_normalized": "name_normalized"})))}

    L = build_groups.load_products()
    L = L.assign(ptype=[taxonomy.product_type(c, n) for c, n in zip(L.category, L.name_normalized)])
    split = assign_splits(sorted(L.ean.dropna().unique()), seed)
    true_ean = L.ean.copy()
    hidden = L.ean.map(lambda e: isinstance(e, str) and split.get(e) == "test").to_numpy()
    Lm = L.copy(); Lm.loc[hidden, "ean"] = None
    truth = {(i, j) for i, j in blocking.true_pairs(L) if hidden[i] and hidden[j]}
    print(f"  system: {int(hidden.sum())} listings with a hidden (test-split) barcode, {len(truth)} true cross-chain pairs", flush=True)
    cands = blocking.candidates(Lm, tf)
    kept = set(zip(cands.i, cands.j))
    chain = L.chain.to_numpy(); has_ean = true_ean.notna().to_numpy(); te = true_ean.to_numpy()
    sq, su = L.size_qty.to_numpy(), L.size_unit.to_numpy()

    def diff_known_size(x, y):
        return pd.notna(sq[x]) and pd.notna(sq[y]) and (su[x] != su[y] or sq[x] != sq[y])

    def equal_known_size(x, y):
        return pd.notna(sq[x]) and pd.notna(sq[y]) and su[x] == su[y] and sq[x] == sq[y]

    res = dict(hidden_listings=int(hidden.sum()), true_pairs=len(truth), candidate_pairs=len(cands),
               blocking_recall=len(truth & kept) / max(1, len(truth)), cutoffs=cuts, scorers={})
    for name, scorer in [("classifier_no_price", None), ("fuzzy", fuzzy_scorer), ("tfidf", tfidf_scorer)]:
        edges = build_groups.classify_pairs(Lm, cands, cuts[name], scorer=scorer)
        root, acc, _ = build_groups.group_edges(Lm, edges)
        groups = Counter(root.values())
        same = lambda x, y: x in root and y in root and root[x] == root[y]  # noqa: E731
        found = [p for p in truth if same(*p)]
        # direct links that touch a hidden listing and join two listings whose true barcode is known
        e = acc[[(hidden[i] or hidden[j]) and has_ean[i] and has_ean[j] and r == "model" for i, j, r in zip(acc.i, acc.j, acc.source)]]
        lvl = {}
        for level, g in e.groupby("level"):
            ok = np.array([te[i] == te[j] for i, j in zip(g.i, g.j)])
            lvl[level] = dict(links=int(len(g)), same_barcode=float(ok.mean()))
        # co-grouped pairs (not only direct links), same condition, excluding pairs with different known sizes
        # (those can legitimately be "same variant, other size" and have different barcodes)
        members = {}
        for i, r in root.items():
            members.setdefault(r, []).append(i)
        n_pred = n_ok = n_eq = n_eq_ok = 0
        for mem in members.values():
            hid = [m for m in mem if has_ean[m]]
            for a_ in range(len(hid)):
                for b_ in range(a_ + 1, len(hid)):
                    x, y = hid[a_], hid[b_]
                    if chain[x] == chain[y] or not (hidden[x] or hidden[y]) or diff_known_size(x, y):
                        continue
                    n_pred += 1; n_ok += te[x] == te[y]
                    if equal_known_size(x, y):
                        n_eq += 1; n_eq_ok += te[x] == te[y]
        prec = n_ok / max(1, n_pred); rec = len(found) / max(1, len(truth))
        prec_eq = n_eq_ok / max(1, n_eq)
        rec_eq_truth = [p for p in truth if equal_known_size(*p)]
        rec_eq = sum(1 for p in rec_eq_truth if same(*p)) / max(1, len(rec_eq_truth))
        res["scorers"][name] = dict(groups=len(groups), listings_in_groups=len(root), links=int(len(acc)),
                                    group_recall=rec, group_pair_precision=prec, group_pair_f1=2 * prec * rec / max(1e-9, prec + rec),
                                    evaluated_group_pairs=n_pred, link_precision_by_level=lvl,
                                    equal_size_precision=prec_eq, equal_size_pairs=n_eq,
                                    equal_size_recall=rec_eq, equal_size_true_pairs=len(rec_eq_truth))
        print(f"  system {name}: recall {rec:.3f}, precision {prec:.3f} on {n_pred} pairs, {len(groups)} groups", flush=True)
    return res


# --------------------------------------------------------------------------------------------- report
def _ms(d, k):
    return f"{d[k]['mean']:.3f} ± {d[k]['std']:.3f}"


def write_md(R: dict) -> str:
    A, B, C, D, E, F = (R.get(k) for k in "ABCDEF")
    L = ["# Sprint 4 results: evaluation of the product matching", "",
         f"Generated by `python -m app.ml.sprint4_eval` on {R['generated']}. Raw numbers: `sprint-4-results.json`.", "",
         "## Ground truth and its limits",
         "- **No hand labels.** The team decided not to hand-label pairs, so every label here comes from barcodes: two listings at "
         "different chains with the same valid EAN are the same product, different EANs are not. The hand-labelling template and scripts "
         "stay in the repo (`app/ml/labelling/`) for anyone who wants to add an independent check later.",
         "- Known label noise: the same product can carry two barcodes (pack variants, re-coded EANs), so some \"false matches\" below are "
         "really correct; most positives involve REWE (it has the most barcodes), so results for pairs of other chains rest on fewer pairs (see C).",
         "- Every split is by EAN: no barcode and no listing appears in two splits (checked in code). Thresholds are tuned on val, numbers are on test.",
         "- All prices come from other regions than Hof; this evaluation is about matching, not about prices.", ""]
    L += ["## A. Pair-level results (test split, mean ± std over 5 seeds)",
          f"Seeds {', '.join(map(str, A['seeds']))}; each seed draws a different split by EAN, different negatives and a different model initialisation. "
          "The pretrained-embedding approach is not rerun here (Hugging Face was not reachable from the evaluation machine); its Sprint 2 result "
          "(F1 0.709 ± 0.022, the weakest approach) is in `matching-results.md`.", "",
          "| Approach | Precision | Recall | F1 | PR-AUC | Hard-negative false-match |", "|---|---|---|---|---|---|"]
    for n in APPROACHES:
        a = A["aggregate"][n]
        L.append(f"| {LABEL[n]} | {_ms(a, 'precision')} | {_ms(a, 'recall')} | {_ms(a, 'f1')} | {_ms(a, 'pr_auc')} | {_ms(a, 'hard_neg_false_match')} |")
    L += ["", "## B. Is the classifier really better? (paired bootstrap and McNemar)",
          f"All test predictions of the 5 seeds pooled ({B['n_pairs']:,} pairs), {B['n_boot']:,} bootstrap resamples of pairs.", "",
          "| Classifier vs | ΔF1 | 95% CI of ΔF1 | Resamples with ΔF1 > 0 | Pairs only the classifier gets right / only the baseline | McNemar p |", "|---|---|---|---|---|---|"]
    for base, v in B["vs"].items():
        L.append(f"| {LABEL[base]} | {v['delta_f1']:+.3f} | [{v['ci95'][0]:+.3f}, {v['ci95'][1]:+.3f}] | {v['share_boot_positive']:.1%} | "
                 f"{v['mcnemar_classifier_only_right']} / {v['mcnemar_baseline_only_right']} | {v['mcnemar_p']:.2g} |")
    L += ["", "Reading: an interval that excludes 0 means the difference is larger than resampling noise on this test data. "
          "Pooling the seeds counts pairs that recur across seeds more than once, so the intervals are somewhat too narrow.", ""]
    L += ["## C. Error analysis by subgroup (pooled test predictions)", "",
          "| Subgroup | Pairs | Positives | Fuzzy F1 | TF-IDF F1 | Classifier P / R / F1 | Classifier false-match rate |", "|---|---|---|---|---|---|---|"]
    for r in C:
        c = r["classifier_no_price"]
        if "f1" in c:
            fmr = "–" if c["false_match_rate"] is None else f"{c['false_match_rate']:.3f}"
            L.append(f"| {r['group']} | {r['pairs']:,} | {r['positives']:,} | {r['fuzzy']['f1']:.3f} | {r['tfidf']['f1']:.3f} | "
                     f"{c['precision']:.3f} / {c['recall']:.3f} / {c['f1']:.3f} | {fmr} |")
        else:
            k = next(iter(c)); kname = "recall" if k == "recall" else "false-match rate"
            L.append(f"| {r['group']} ({kname}) | {r['pairs']:,} | {r['positives']:,} | {r['fuzzy'][k]:.3f} | {r['tfidf'][k]:.3f} | {c[k]:.3f} | |")
    L += ["", "## D. What causes the errors (rule-based buckets over all pooled classifier errors)", D["note"], ""]
    for kind, title in [("false_matches", "False matches (predicted same, different barcode)"), ("missed_matches", "Missed matches (same barcode, predicted different)")]:
        L += [f"**{title}: {D[kind]['n']:,}**", "", "| Cause | Errors | Share of errors | Base rate | Lift |", "|---|---|---|---|---|"]
        L += [f"| {k} | {v['n']:,} | {v['share']:.0%} | {v['base_rate']:.0%} | {v['lift']:.1f} |"
              for k, v in sorted(D[kind]["causes"].items(), key=lambda kv: -kv[1]["lift"])]
        L.append("")
    ex = R["examples"]
    L += ["Examples (seed 42):", "", "| Kind | Chain A: name | Chain B: name | Classifier score | Fuzzy score |", "|---|---|---|---|---|"]
    for kind, title in [("false_matches", "false match"), ("missed_matches", "missed match"),
                        ("classifier_right_fuzzy_wrong", "classifier right, fuzzy wrong"), ("classifier_wrong_fuzzy_right", "classifier wrong, fuzzy right")]:
        for r in ex[kind][:4]:
            L.append(f"| {title} | {r['a_chain']}: {r['a_name']} | {r['b_chain']}: {r['b_name']} | {r['s_classifier_no_price']:.3f} | {r['s_fuzzy']:.3f} |")
    L += ["", "## E. Which features matter, and the precision / recall trade-off (seed-42 classifier)", "",
          "Permutation importance: drop in test PR-AUC when one feature is shuffled (10 repeats).", "", "| Feature | PR-AUC drop |", "|---|---|"]
    L += [f"| {r['feature']} | {r['drop_in_pr_auc']:.3f} ± {r['std']:.3f} |" for r in E["permutation_importance"][:10]]
    L += ["", f"Threshold sweep (the threshold tuned on val is {E['val_threshold']:.3f}; the app uses t_lo = 0.399 for any link and t_hi = 0.512 for exact / same product):", "",
          "| Threshold | Precision | Recall | F1 | Predicted matches |", "|---|---|---|---|---|"]
    L += [f"| {r['threshold']:.2f} | {r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} | {r['predicted_matches']:,} |" for r in E["threshold_sweep"]]
    if F:
        L += ["", "## F. End-to-end evaluation of the app's matching pipeline (barcodes hidden)",
              f"The whole pipeline that fills the app's product groups (blocking → scores → match levels → grouping with conflict checks) was run on all "
              f"29,484 listings with the barcodes of the **{F['hidden_listings']:,} listings whose EAN is in the test split hidden**. Those listings form "
              f"**{F['true_pairs']:,} true cross-chain pairs**. The same pipeline was run three times: with the app's classifier and, as baselines, with "
              "fuzzy and TF-IDF scores in its place (their cut-offs tuned on val with the same rules). Blocking is shared, so its recall "
              f"({F['blocking_recall']:.1%} of the true pairs reach the candidate list) caps every scorer.", "",
              "Two precision columns: *same-article precision* counts only co-grouped pairs whose two package sizes are known and equal "
              "(the app claims these are the same article, so they must share a barcode); *broad precision* also counts pairs where a size is "
              "unknown, which the app shows as \"same product, size unknown\" and which can legitimately be another pack size, so it is a lower bound. "
              "Pair counts grow with the square of group size, so a few large generic groups (\"Nudeln\", \"Bio Eier\") weigh heavily in the broad column.", "",
              "| Scorer | Cut-offs t_lo / t_hi | Groups | Listings in groups | Recall: true pairs in one group | Recall, pairs with equal known sizes | Same-article precision | Broad precision (lower bound) |",
              "|---|---|---|---|---|---|---|---|"]
        for n, v in F["scorers"].items():
            c = F["cutoffs"][n]
            L.append(f"| {LABEL[n]} | {c['t_lo']:.3f} / {c['t_hi']:.3f} | {v['groups']:,} | {v['listings_in_groups']:,} | {v['group_recall']:.3f} | "
                     f"{v['equal_size_recall']:.3f} (of {v['equal_size_true_pairs']}) | {v['equal_size_precision']:.3f} (n = {v['equal_size_pairs']:,}) | "
                     f"{v['group_pair_precision']:.3f} (n = {v['evaluated_group_pairs']:,}) |")
        L += ["", "Precision of the direct links shown in the app, per match level (model links that touch a hidden listing and join two listings with a known barcode):", "",
              "| Scorer | exact | same product, size unknown | similar (other brand) | same variant, other size* |", "|---|---|---|---|---|"]
        for n, v in F["scorers"].items():
            lv = v["link_precision_by_level"]
            cell = lambda k: f"{lv[k]['same_barcode']:.2f} (n = {lv[k]['links']})" if k in lv else "–"  # noqa: E731
            L.append(f"| {LABEL[n]} | {cell('exact')} | {cell('same_product_size_unknown')} | {cell('similar_other_brand')} | {cell('same_variant_other_size')} |")
        L += ["", "\\* Different sizes always have different barcodes, so \"same barcode\" cannot measure this level (expected to be near 0). "
              "\"Similar\" is meant to link comparable products of other brands, so a low share there is by design, not an error.",
              "Co-grouped pairs whose two known sizes differ are left out of the precision column for the same reason."]
    L += ["", "## Conclusions",
          *R["conclusions"], ""]
    return "\n".join(L)


def conclusions(R: dict) -> list[str]:
    A, B, F = R["A"], R["B"], R.get("F")
    c, f, t = (A["aggregate"][n]["f1"]["mean"] for n in ("classifier_no_price", "fuzzy", "tfidf"))
    out = [f"- On pairs, the classifier's F1 ({c:.3f}) is above fuzzy ({f:.3f}, ΔF1 {B['vs']['fuzzy']['delta_f1']:+.3f}, 95% CI "
           f"[{B['vs']['fuzzy']['ci95'][0]:+.3f}, {B['vs']['fuzzy']['ci95'][1]:+.3f}]) and above TF-IDF ({t:.3f}, ΔF1 {B['vs']['tfidf']['delta_f1']:+.3f}, "
           f"CI [{B['vs']['tfidf']['ci95'][0]:+.3f}, {B['vs']['tfidf']['ci95'][1]:+.3f}])."]
    if F:
        s = F["scorers"]; cl, fz = s["classifier_no_price"], s["fuzzy"]
        out.append(f"- End to end, with barcodes hidden, the app pipeline puts {cl['group_recall']:.0%} of the true pairs into one group. Where it claims the same "
                   f"article (equal known sizes) it is right {cl['equal_size_precision']:.0%} of the time (n = {cl['equal_size_pairs']}); the same pipeline with fuzzy "
                   f"scores groups {fz['group_recall']:.0%} of the true pairs but is right on same-article claims only {fz['equal_size_precision']:.0%} of the time "
                   f"(n = {fz['equal_size_pairs']}). The broad precision, which also counts size-unknown pairs, is much lower for every scorer "
                   f"(classifier {cl['group_pair_precision']:.0%}, fuzzy {fz['group_pair_precision']:.0%}): generic names group different pack sizes, which is the "
                   "main weakness of the groups and why size-unknown listings are never ranked.")
        lv = cl["link_precision_by_level"].get("exact")
        if lv:
            out.append(f"- Model-made \"exact\" links share the hidden barcode in {lv['same_barcode']:.0%} of cases (n = {lv['links']}; fuzzy: "
                       f"{fz['link_precision_by_level'].get('exact', {}).get('same_barcode', float('nan')):.0%}). Some of the rest is barcode noise (same product, two EANs), "
                       "but the level is too strong a claim without a barcode, so the app now labels model links \"likely same product\" and keeps "
                       "\"same barcode\" for links backed by an EAN.")
    D = R["D"]
    # main cause = the most frequent one among causes clearly over-represented in the errors (lift >= 2)
    top = lambda kind: max(((k, v) for k, v in D[kind]["causes"].items() if v["lift"] >= 2), key=lambda kv: kv[1]["share"])  # noqa: E731
    (fk, fv), (mk, mv) = top("false_matches"), top("missed_matches")
    out += [f"- Main error causes (D: most frequent cause with lift ≥ 2): false matches - \"{fk}\" ({fv['share']:.0%} of them, {fv['lift']:.1f}× its base rate); "
            f"missed matches - \"{mk}\" ({mv['share']:.0%}, {mv['lift']:.1f}×). Most missed matches fit no single rule, and both causes point to "
            "information the names do not carry (a brand field, the size), which only barcodes or better source data can supply.",
            "- Price forecasting is not attempted: 98% of the price series have a single observation, so no model could be checked against the "
            "\"next price = last price\" baseline. It stays future work and needs weekly collection first.",
            "- Without hand labels every number rests on barcode labels; the match levels \"same variant, other size\" and \"similar\" cannot be validated "
            "this way and stay labelled as model suggestions in the app."]
    return out


def main(system: bool = True) -> dict:
    listings = load_all()
    print("A: pair level, 5 seeds", flush=True)
    A, P, keep = pair_level(listings, SEEDS)
    POOLED.parent.mkdir(parents=True, exist_ok=True); P.to_parquet(POOLED, index=False)
    print("B-E", flush=True)
    R = dict(generated=str(date.today()), A=A, B=significance(P), C=subgroups(P), D=error_causes(P), examples=error_examples(P),
             E=importance_and_sweep(keep))
    if system:
        print("F: system level", flush=True)
        R["F"] = system_level()
    R["conclusions"] = conclusions(R)
    OUT_JSON.write_text(json.dumps(R, indent=1, default=float))
    OUT_MD.write_text(write_md(R))
    print(f"wrote {OUT_MD}")
    return R


def from_pooled() -> dict:
    """Recompute B, C, D and the examples from the saved pooled predictions; keep A, E and F from the existing JSON."""
    R = json.loads(OUT_JSON.read_text()); P = pd.read_parquet(POOLED)
    R.update(B=significance(P), C=subgroups(P), D=error_causes(P), examples=error_examples(P), generated=str(date.today()))
    R["conclusions"] = conclusions(R)
    OUT_JSON.write_text(json.dumps(R, indent=1, default=float)); OUT_MD.write_text(write_md(R))
    print(f"wrote {OUT_MD}")
    return R


def only_system() -> dict:
    """Recompute part F (and the report) and keep A-E from the existing JSON."""
    R = json.loads(OUT_JSON.read_text())
    R["F"] = system_level(); R["generated"] = str(date.today())
    R["conclusions"] = conclusions(R)
    OUT_JSON.write_text(json.dumps(R, indent=1, default=float)); OUT_MD.write_text(write_md(R))
    print(f"wrote {OUT_MD}")
    return R


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-system", action="store_true")
    ap.add_argument("--only-system", action="store_true", help="recompute part F only, keep A-E from sprint-4-results.json")
    ap.add_argument("--from-pooled", action="store_true", help="recompute B-D from the saved pooled predictions")
    a = ap.parse_args()
    only_system() if a.only_system else from_pooled() if a.from_pooled else main(system=not a.no_system)
