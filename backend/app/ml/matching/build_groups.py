"""Build product groups from predicted matches.   python -m app.ml.matching.build_groups

Reads products (never modifies names, sizes or prices), generates candidate pairs (blocking.py), scores them with the
persisted classifier (predict.py), classifies each pair into a match level, merges listings into groups under conflict
checks, and writes product_groups, product_matches and products.product_group_id / match_level / match_confidence.
A rerun clears and rebuilds all of this (same input -> same output).

Levels (cut-offs t_hi and t_lo come from the validation split, see app/ml/models/matching_clf.json):
  exact                    same valid EAN (confidence 1.0, source "ean"), or both sizes known and equal and score >= t_hi
  same_product_size_unknown score >= t_hi but at least one size is unknown (shown, never ranked by unit price)
  same_variant_other_size  both sizes known and different, score with sizes treated as equal >= t_hi
  similar_other_brand      t_lo <= score < t_hi: comparable product (different brand / variant); weakest level
Pairs below t_lo are not linked. Two listings with different valid EANs are never "exact".

Link constraint (Sprint 3b): a model-based link needs a shared product type (taxonomy.py: source category, else the head
noun of the name; compatible parent / sub types, unknown type = no link). Same-EAN links are exempt. "same variant, other
size" additionally needs the same first word (brand proxy) or a name token-set ratio >= 0.95; otherwise it is only "similar".

Grouping: edges sorted by level and confidence; two components merge only if no pair of members conflicts
(incompatible product types, different valid EANs with the same known size, or different fat % / percentages in the names); groups hold at most
MAX_GROUP listings; "similar" edges can only attach a listing that is not yet in a group.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import text

from app.database.connection import SessionLocal, engine, init_db
from app.ml.matching import blocking, predict
from app.ml.matching import taxonomy
from app.ml.matching.features import percents
from app.utils.text import EN_DE, normalize

MAX_GROUP = 25
REPORT = Path(__file__).resolve().parents[4] / "documentation" / "build-groups-report.json"
RANK = {"exact": 0, "same_product_size_unknown": 1, "same_variant_other_size": 2, "similar_other_brand": 3}


def load_products() -> pd.DataFrame:
    return pd.read_sql(text("""
        select p.id, c.name chain, c.chain_type, p.name, p.name_normalized, p.brand, p.ean, p.category_id, cat.name category,
               p.package_quantity size_qty, p.package_unit size_unit
        from products p join chains c on c.id = p.chain_id left join categories cat on cat.id = p.category_id order by p.id"""), engine)


def _same_brand_proxy(na: str, nb: str) -> bool:
    from rapidfuzz import fuzz
    fa, fb = na.split()[:1], nb.split()[:1]
    return bool(fa and fa == fb) or fuzz.token_set_ratio(na, nb) >= 95


def classify_pairs(L: pd.DataFrame, cands: pd.DataFrame, cut: dict, stats_out: dict | None = None, scorer=None) -> pd.DataFrame:
    """Score candidate pairs and assign levels. Returns edges (i, j, level, confidence, source).
    scorer(a, b, counterfactual_size=False) -> scores; default: the persisted classifier (the Sprint 4 evaluation
    passes baseline scorers here to run the same pipeline with fuzzy / TF-IDF scores)."""
    scorer = scorer or predict.score_pairs
    t_hi, t_lo = cut["t_hi"], cut["t_lo"]
    if "ptype" not in L.columns:
        L = L.assign(ptype=[taxonomy.product_type(c, n) for c, n in zip(L.category, L.name_normalized)])
    a, b = L.iloc[cands.i.to_numpy()].reset_index(drop=True), L.iloc[cands.j.to_numpy()].reset_index(drop=True)
    same_ean = (a.ean.notna() & (a.ean == b.ean)).to_numpy()
    diff_ean = (a.ean.notna() & b.ean.notna() & (a.ean != b.ean)).to_numpy()
    sk = (a.size_qty.notna() & b.size_qty.notna()).to_numpy()
    same_unit = sk & (a.size_unit == b.size_unit).to_numpy()
    equal = same_unit & (a.size_qty == b.size_qty).to_numpy()
    s = scorer(a, b)
    s_cf = scorer(a, b, counterfactual_size=True)
    level, conf, src = [], [], []
    type_bad = 0
    for k in range(len(cands)):
        if same_ean[k]:
            level.append("exact"); conf.append(1.0); src.append("ean"); continue
        if not taxonomy.compatible(a.ptype[k], b.ptype[k]):      # no shared product type: no model-based link
            type_bad += 1
            level.append(None); conf.append(0.0); src.append("model"); continue
        L_, c_ = None, 0.0
        if sk[k] and not same_unit[k]:
            pass                                                       # grams vs millilitres: not the same product
        elif equal[k]:
            if diff_ean[k]:
                pass                                                   # same size, different article: not a match
            elif s[k] >= t_hi: L_, c_ = "exact", s[k]
            elif s[k] >= t_lo: L_, c_ = "similar_other_brand", s[k]
        elif sk[k]:                                                    # known, different sizes
            if s_cf[k] >= t_hi and _same_brand_proxy(a.name_normalized[k], b.name_normalized[k]): L_, c_ = "same_variant_other_size", s_cf[k]
            elif s_cf[k] >= t_lo: L_, c_ = "similar_other_brand", s_cf[k]
        else:                                                          # at least one size unknown
            if s[k] >= t_hi and not diff_ean[k]: L_, c_ = "same_product_size_unknown", s[k]
            elif s[k] >= t_lo: L_, c_ = "similar_other_brand", s[k]
        level.append(L_); conf.append(round(float(c_), 4)); src.append("model")
    e = cands[["i", "j"]].assign(level=level, confidence=conf, source=src)
    if stats_out is not None:
        stats_out["pairs_rejected_by_product_type"] = type_bad
    return e[e.level.notna()].reset_index(drop=True)


_SIZE_EXPR = re.compile(r"\d+(?:[.,]\d+)?\s*(?:[-–]\s*\d+(?:[.,]\d+)?\s*)?(?:[x×]\s*\d+(?:[.,]\d+)?\s*)?\+?\s*"
                        r"(?:kg|gramm|gr\b|g|liter|ltr|cl|ml|l|stück|stuck|stk|st|er|pack|wl|blatt|beutel|tabs|%)(?![a-z])")
_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def variant_numbers(name: str) -> frozenset:
    """Numbers in a name that are NOT package sizes or percentages: diaper size 'Gr. 3', flour type 405, ... Two names
    with different such numbers are different variants."""
    t = re.sub(r"\bgr\.?\s*(\d)", r"größe \1", name.lower())
    t = _SIZE_EXPR.sub(" ", t)
    return frozenset(f"{float(n.replace(',', '.')):g}" for n in _NUM.findall(t))


def ean_conflict(L, x: int, y: int) -> bool:
    """Two different articles (different valid EANs) of the same known size: never in one group."""
    ex, ey = L.ean[x], L.ean[y]
    return bool(isinstance(ex, str) and isinstance(ey, str) and ex != ey and pd.notna(L.size_qty[x]) and pd.notna(L.size_qty[y])
                and L.size_unit[x] == L.size_unit[y] and L.size_qty[x] == L.size_qty[y])


def variant_conflict(L, pcts, x: int, y: int) -> bool:
    """Different fat % / percentages, or different non-size numbers (diaper size 3 vs 4, flour type 405 vs 550)."""
    if pcts[x] and pcts[y] and pcts[x] != pcts[y]:
        return True
    vx, vy = L.vnum[x], L.vnum[y]
    return bool(vx and vy and vx != vy)


def type_conflict(ptype, A, B) -> bool:
    """Two groups whose known product types are incompatible are never merged (type sets are tiny, so this is cheap)."""
    ta = {ptype[i] for i in A if ptype[i] is not None}; tb = {ptype[i] for i in B if ptype[i] is not None}
    return any(not taxonomy.compatible(x, y) for x in ta for y in tb)


def group_edges(L: pd.DataFrame, edges: pd.DataFrame) -> tuple[dict[int, int], pd.DataFrame]:
    """Union-find with conflict checks. Returns (member -> group root, accepted edges)."""
    pcts = [frozenset(percents(n)) for n in L.name]
    L = L.assign(vnum=[variant_numbers(n) for n in L.name])
    if "ptype" not in L.columns:
        L = L.assign(ptype=[taxonomy.product_type(c, n) for c, n in zip(L.category, L.name_normalized)])
    ptype = list(L.ptype)
    parent = list(range(len(L))); members = {i: [i] for i in range(len(L))}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x

    order = edges.assign(r=edges.level.map(RANK)).sort_values(["r", "confidence", "i", "j"], ascending=[True, False, True, True])
    accepted, rejected = [], Counter()
    for r in order.itertuples(index=False):
        ra, rb = find(r.i), find(r.j)
        if ra == rb:
            accepted.append(r); continue
        A, B = members[ra], members[rb]
        if len(A) + len(B) > MAX_GROUP: rejected["too_big"] += 1; continue
        if r.level == "similar_other_brand" and len(A) > 1 and len(B) > 1: rejected["similar_merge"] += 1; continue
        if any(ean_conflict(L, x, y) for x in A for y in B): rejected["ean_conflict"] += 1; continue
        if r.source != "ean" and type_conflict(ptype, A, B): rejected["type_conflict"] += 1; continue   # a shared barcode overrides the type heuristic
        # same valid EAN is certain, so it overrides the variant heuristics; model edges must pass them
        if r.source != "ean" and any(variant_conflict(L, pcts, x, y) for x in A for y in B): rejected["variant_conflict"] += 1; continue
        parent[rb] = ra; members[ra] = A + B; del members[rb]
        accepted.append(r)
    acc = pd.DataFrame(accepted, columns=order.columns) if accepted else order.iloc[:0]
    root = {i: find(i) for i in range(len(L))}
    acc = acc[[root[i] == root[j] for i, j in zip(acc.i, acc.j)]]
    grouped = Counter(root.values())
    return {i: r for i, r in root.items() if grouped[r] > 1}, acc, dict(rejected)


def english_name(norm: str) -> str | None:
    rev = {normalize(de): en for en, des in EN_DE.items() for de in (des if isinstance(des, (list, tuple)) else [des])}
    toks = norm.split(); out = [rev.get(t, t) for t in toks]
    return " ".join(out) if out != toks else None


def write(L: pd.DataFrame, root: dict, acc: pd.DataFrame, version: str) -> dict:
    db = SessionLocal()
    try:
        db.execute(text("UPDATE products SET product_group_id=NULL, match_level=NULL, match_confidence=NULL"))
        db.execute(text("DELETE FROM product_matches")); db.execute(text("DELETE FROM product_groups"))
        db.execute(text("ALTER SEQUENCE product_groups_id_seq RESTART WITH 1")); db.execute(text("ALTER SEQUENCE product_matches_id_seq RESTART WITH 1"))
        by_root: dict[int, list[int]] = defaultdict(list)
        for i, r in root.items(): by_root[r].append(i)
        deg = Counter(list(acc.i) + list(acc.j))
        gid_of = {}
        for gid, (r, mem) in enumerate(sorted(by_root.items(), key=lambda kv: min(kv[1])), start=1):
            head = sorted(mem, key=lambda i: (-deg[i], len(L.name[i]), L.id[i]))[0]
            name = L.name[head]
            db.execute(text("INSERT INTO product_groups (id, name, name_en, category_id) VALUES (:i,:n,:e,:c)"),
                       dict(i=gid, n=name[:200], e=(english_name(L.name_normalized[head]) or None), c=None if pd.isna(L.category_id[head]) else int(L.category_id[head])))
            for m in mem: gid_of[m] = gid
        best: dict[int, tuple] = {}
        rows = []
        for r in acc.itertuples(index=False):
            rows.append(dict(a=int(L.id[r.i]), b=int(L.id[r.j]), g=gid_of[r.i], l=r.level, c=float(r.confidence), s=r.source, v=version))
            for x in (r.i, r.j):
                cur = best.get(x)
                if cur is None or (RANK[r.level], -r.confidence) < (RANK[cur[0]], -cur[1]): best[x] = (r.level, float(r.confidence))
        db.execute(text("INSERT INTO product_matches (product_a_id, product_b_id, group_id, level, confidence, source, model_version) "
                        "VALUES (:a,:b,:g,:l,:c,:s,:v)"), rows)
        db.execute(text("UPDATE products SET product_group_id=:g, match_level=:l, match_confidence=:c WHERE id=:id"),
                   [dict(g=gid_of[i], l=lv, c=c, id=int(L.id[i])) for i, (lv, c) in best.items()])
        db.commit()
    finally:
        db.close()
    return dict(groups=len(by_root), grouped_listings=len(root), edges=len(acc))


def stats(L: pd.DataFrame, root: dict, acc: pd.DataFrame) -> dict:
    sizes = Counter(root.values())
    dist = Counter(min(v, 10) for v in sizes.values())
    ean_conflicts = variant_conflicts = type_conflicts = 0
    ptype = [taxonomy.product_type(c, n) for c, n in zip(L.category, L.name_normalized)]
    pcts = [frozenset(percents(n)) for n in L.name]
    L = L.assign(vnum=[variant_numbers(n) for n in L.name])
    by_root = defaultdict(list)
    for i, r in root.items(): by_root[r].append(i)
    for mem in by_root.values():
        pairs = [(x, y) for k, x in enumerate(mem) for y in mem[k + 1:]]
        ean_conflicts += any(ean_conflict(L, x, y) for x, y in pairs)
        variant_conflicts += any(variant_conflict(L, pcts, x, y) for x, y in pairs)
        type_conflicts += any(ptype[x] is not None and ptype[y] is not None and not taxonomy.compatible(ptype[x], ptype[y]) for x, y in pairs)
    exact_bad = int(sum(1 for r in acc.itertuples() if r.level == "exact" and r.source == "model"
                        and isinstance(L.ean[r.i], str) and isinstance(L.ean[r.j], str)))
    return dict(group_size_distribution={("10+" if k == 10 else str(k)): v for k, v in sorted(dist.items())},
                groups_with_ean_conflict=ean_conflicts, groups_with_variant_conflict=variant_conflicts, groups_with_type_conflict=type_conflicts, model_exact_edges_between_two_different_eans=exact_bad,
                edges_by_level=acc.level.value_counts().to_dict(), edges_by_source=acc.source.value_counts().to_dict(),
                listings=len(L), listings_in_groups=len(root))


def main() -> dict:
    init_db()
    bundle = predict.load(); meta = bundle["meta"]
    L = load_products()
    L = L.assign(ptype=[taxonomy.product_type(c, n) for c, n in zip(L.category, L.name_normalized)])
    cands = blocking.candidates(L, bundle["tfidf"])
    truth = blocking.true_pairs(L)
    rec = blocking.blocking_recall(cands, truth)
    comp = [(L.ptype[i] is not None and L.ptype[j] is not None, taxonomy.compatible(L.ptype[i], L.ptype[j])) for i, j in truth]
    rec["taxonomy_on_true_pairs"] = dict(pairs=len(comp), compatible=sum(c for _, c in comp), unknown_type=sum(not k for k, _ in comp),
                                         incompatible=sum(k and not c for k, c in comp))   # cost of the type rule on EAN-true pairs
    extra: dict = {}
    edges = classify_pairs(L, cands, meta["cutoffs"], extra)
    root, acc, rejected = group_edges(L, edges)
    st = stats(L, root, acc)
    w = write(L, root, acc, meta["version"])
    digest = hashlib.sha256(json.dumps(sorted(zip(map(int, acc.i), map(int, acc.j), acc.level)), default=str).encode()).hexdigest()[:12]
    out = dict(model=meta["version"], cutoffs=meta["cutoffs"], blocking=rec, edges_before_grouping=len(edges), pre_grouping=extra, listings_with_known_type=int(L.ptype.notna().sum()),
               rejected_merges=rejected, write=w, stats=st, digest=digest)
    if REPORT.parent.is_dir():          # the documentation folder is not part of the production image
        REPORT.write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps(out, indent=1, default=float))
    return out


if __name__ == "__main__":
    main()
