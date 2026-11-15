import numpy as np
import pandas as pd
import pytest

from app.ml.matching import blocking, predict
from app.ml.matching.build_groups import classify_pairs, ean_conflict, group_edges, variant_numbers


def listings(rows):
    L = pd.DataFrame(rows, columns=["id", "chain", "name", "ean", "size_qty", "size_unit"])
    L["name_normalized"] = L.name.str.lower()
    L["brand"] = None; L["category"] = None; L["category_id"] = None; L["chain_type"] = "supermarket"
    return L


def edges(*e):
    return pd.DataFrame(e, columns=["i", "j", "level", "confidence", "source"])


def test_no_group_mixes_two_valid_eans_of_same_size():
    L = listings([(1, "REWE", "Haferflocken 500g", "4008400402222", 500, "g"), (2, "Lidl", "Haferflocken 500g", "4008400402222", 500, "g"),
                  (3, "Netto", "Haferflocken Bio 500g", "4311501400004", 500, "g")])   # different article, same size
    e = edges((0, 1, "exact", 1.0, "ean"), (1, 2, "exact", 0.9, "model"))
    root, acc, rejected = group_edges(L, e)
    assert len({root[0], root[1]}) == 1 and 2 not in root
    assert rejected.get("ean_conflict", 0) == 1
    assert not ean_conflict(L, 0, 1) and ean_conflict(L, 1, 2)


def test_variant_numbers_block_merge():
    L = listings([(1, "REWE", "Pampers Windeln Gr. 3 34 Stück", None, 34, "piece"), (2, "dm", "Pampers Windeln Gr. 4 30 St", None, 30, "piece")])
    root, acc, rejected = group_edges(L, edges((0, 1, "same_variant_other_size", 0.9, "model")))
    assert root == {} and rejected["variant_conflict"] == 1
    assert variant_numbers("Milch 1,5 % 1l") == frozenset() and variant_numbers("Pampers Gr. 3 6-10kg 34 Stück") == frozenset({"3"})


def test_similar_edges_only_attach_ungrouped_listings_and_groups_are_capped():
    L = listings([(k, f"C{k % 3}", f"Produkt {'abcdef'[k]}", None, None, None) for k in range(6)])
    e = edges((0, 1, "exact", 0.9, "model"), (2, 3, "exact", 0.9, "model"), (1, 2, "similar_other_brand", 0.5, "model"), (3, 4, "similar_other_brand", 0.5, "model"))
    root, acc, rejected = group_edges(L, e)
    assert root[0] == root[1] and root[2] == root[3] and root[0] != root[2]    # two multi-member groups are not merged by "similar"
    assert root[4] == root[2]                                                  # a lone listing may join
    assert rejected["similar_merge"] == 1


def test_grouping_is_deterministic():
    L = listings([(k, f"C{k % 2}", f"Butter {'xyz'[k % 3]}", None, None, None) for k in range(8)])
    e = edges(*[(i, j, "same_product_size_unknown", 0.6, "model") for i in range(8) for j in range(i + 1, 8) if (i + j) % 3 == 0])
    r1 = group_edges(L, e); r2 = group_edges(L, e.sample(frac=1, random_state=1))
    assert r1[0] == r2[0]


@pytest.fixture(scope="module")
def cut():
    return predict.load()["meta"]["cutoffs"]


def test_levels_follow_cutoffs(cut):
    mk = lambda n1, s1, n2, s2: listings([(1, "REWE", n1, None, s1, "g" if s1 else None), (2, "Lidl", n2, None, s2, "g" if s2 else None)])  # noqa: E731
    cands = pd.DataFrame({"i": [0], "j": [1]})
    same = classify_pairs(mk("Weihenstephan Butter 250g", 250, "Weihenstephan Butter 250g", 250), cands, cut)
    assert same.level.iloc[0] == "exact" and same.confidence.iloc[0] >= cut["t_hi"]
    other = classify_pairs(mk("Weihenstephan Butter 250g", 250, "Weihenstephan Butter 500g", 500), cands, cut)
    assert other.level.iloc[0] == "same_variant_other_size"
    unknown = classify_pairs(mk("Weihenstephan Butter 250g", 250, "Weihenstephan Butter", None), cands, cut)
    assert unknown.level.iloc[0] in ("same_product_size_unknown", "similar_other_brand")
    none = classify_pairs(mk("Weihenstephan Butter 250g", 250, "Tomaten Dose 400g", 400), cands, cut)
    assert none.empty
    assert (same.confidence.min() >= cut["t_lo"])


def test_same_ean_is_always_exact_confidence_one(cut):
    L = listings([(1, "REWE", "Alpenhain Obazda 125g", "4008400402222", 125, "g"), (2, "Lidl", "Obazda klassisch", "4008400402222", None, None)])
    e = classify_pairs(L, pd.DataFrame({"i": [0], "j": [1]}), cut)
    assert e.level.iloc[0] == "exact" and e.confidence.iloc[0] == 1.0 and e.source.iloc[0] == "ean"


def test_different_valid_eans_never_exact(cut):
    L = listings([(1, "REWE", "Zarte Filets vom Hering", "4008400402222", None, None), (2, "Lidl", "Zarte Filets vom Hering", "4311501400004", None, None)])
    e = classify_pairs(L, pd.DataFrame({"i": [0], "j": [1]}), cut)
    assert e.empty or e.level.iloc[0] not in ("exact", "same_product_size_unknown")


def test_model_scoring_batch_equals_single():
    a = {"name": "Butter 250g", "size_qty": 250, "size_unit": "g"}; b = {"name": "Butter 250 g", "size_qty": 250, "size_unit": "g"}
    batch = predict.score_pairs(pd.DataFrame([a, a]), pd.DataFrame([b, b]))
    assert np.isclose(batch[0], predict.score_pair(a, b)) and 0 <= batch[0] <= 1


def test_blocking_keeps_shared_token_pairs_and_ean_pairs():
    L = pd.DataFrame({"chain": ["A", "B", "C", "A"], "name_normalized": ["weihenstephan butter", "butter weihenstephan 250g", "tomate", "gurke"],
                      "ean": [None, None, "4008400402222", "4008400402222"], "category": [None] * 4})
    c = blocking.candidates(L, predict.load()["tfidf"], rare_df=3)
    pairs = {(r.i, r.j): r.channels for r in c.itertuples()}
    assert (0, 1) in pairs and (2, 3) in pairs and "ean" in pairs[(2, 3)]
