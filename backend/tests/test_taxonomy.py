import pandas as pd
import pytest

from app.ml.matching import taxonomy as T
from app.ml.matching.build_groups import classify_pairs, group_edges
from app.ml.matching import predict
from app.utils.text import normalize


def t(name, category=None):
    return T.product_type(category, normalize(name))


@pytest.mark.parametrize("name,expected", [
    ("Weihenstephan Vollmilch 3,5%", ("dairy", "milk")), ("Landliebe Butter 250g", ("dairy", "butter")),
    ("Nivea Sonnencreme LSF 50", ("care", "sun")), ("Odol med 3 Zahnpasta", ("care", "oral")),
    ("Hohes C Multivitaminsaft", ("beverage", "juice")), ("Barilla Spaghetti Nr. 5", ("pantry", "pasta")),
    ("Pampers Windeln Gr. 4", ("baby", "diaper")), ("Persil Waschmittel Pulver", ("household", "laundry")),
    ("Schär Landbrot mit Buchweizen", ("bread", "bread")),            # not "weizen" = beer: head noun is Landbrot
])
def test_head_noun_decides(name, expected):
    assert t(name) == expected


def test_category_used_when_name_has_no_hit_and_coarse_categories_only_split_food_from_nonfood():
    assert t("Kinder Maxi King", "Käse, Eier & Molkerei") == ("food_any", None)     # coarse REWE category is unreliable
    assert t("Hakle Traumweich", "Drogerie & Kosmetik") == ("nonfood_any", None)
    assert t("Frosta Fertiggericht", "Tiefkühlgerichte") is None or t("Frosta Fertiggericht", "Tiefkühlgerichte")[0] in T.FOOD
    assert t("Parkside Schraubendreher Set", "Schraubendreher") is None             # unknown: never linked by the model


def test_compatibility_rules():
    assert T.compatible(("dairy", "milk"), ("dairy", None)) and T.compatible(("dairy", "milk"), ("food_any", None))
    assert not T.compatible(("dairy", "milk"), ("dairy", "butter"))
    assert not T.compatible(("beverage", "juice"), ("care", "oral"))                 # juice vs toothpaste
    assert not T.compatible(("food_any", None), ("nonfood_any", None))
    assert not T.compatible(None, ("dairy", None)) and not T.compatible(None, None)  # unknown type: no link


def _L(rows):
    L = pd.DataFrame(rows, columns=["id", "chain", "name", "ean", "size_qty", "size_unit", "category"])
    L["name_normalized"] = L.name.map(normalize); L["brand"] = None; L["category_id"] = None; L["chain_type"] = "supermarket"
    return L


def test_model_links_need_a_shared_type_but_same_ean_is_exempt():
    cut = predict.load()["meta"]["cutoffs"]
    pair = pd.DataFrame({"i": [0], "j": [1]})
    ok = [(1, "REWE", "Hohes C Multivitaminsaft 1l", None, 1000, "ml", None), (2, "Lidl", "Hohes C Multivitaminsaft 1l", None, 1000, "ml", None)]
    assert len(classify_pairs(_L(ok), pair, cut)) == 1
    # identical names without a head noun, but one is filed as food and one as non-food: the model alone would link them
    clash = [(1, "REWE", "Classic Edition Premium 1l", None, 1000, "ml", "Lebensmittel"), (2, "Lidl", "Classic Edition Premium 1l", None, 1000, "ml", "Haus & Freizeit")]
    out = {}
    assert classify_pairs(_L(clash), pair, cut, out).empty and out["pairs_rejected_by_product_type"] == 1
    unknown = [(1, "REWE", "Classic Edition Premium 1l", None, 1000, "ml", None), (2, "Lidl", "Classic Edition Premium 1l", None, 1000, "ml", None)]
    assert classify_pairs(_L(unknown), pair, cut).empty                      # unknown type on both sides: no model link
    eans = [(1, "REWE", "Classic Edition Premium 1l", "4008400402222", 1000, "ml", "Lebensmittel"), (2, "Lidl", "Classic Edition Premium 1l", "4008400402222", 1000, "ml", "Haus & Freizeit")]
    assert classify_pairs(_L(eans), pair, cut).level.iloc[0] == "exact"      # a shared barcode overrides


def test_same_variant_needs_same_first_word():
    cut = predict.load()["meta"]["cutoffs"]
    rows = [(1, "REWE", "NAIF Sonnencreme Baby 100ml", None, 100, "ml", None), (2, "dm", "V.SUN Sonnencreme Baby 200ml", None, 200, "ml", None)]
    e = classify_pairs(_L(rows), pd.DataFrame({"i": [0], "j": [1]}), cut)
    assert e.empty or e.level.iloc[0] != "same_variant_other_size"


def test_group_merge_refuses_incompatible_types():
    L = _L([(1, "REWE", "Milch Frisch", None, None, None, None), (2, "Lidl", "Milch Frisch", None, None, None, None),
            (3, "Netto", "Odol Zahnpasta", None, None, None, None), (4, "ALDI", "Odol Zahnpasta", None, None, None, None)])
    e = pd.DataFrame([(0, 1, "same_product_size_unknown", 0.9, "model"), (2, 3, "same_product_size_unknown", 0.9, "model"),
                      (1, 2, "same_product_size_unknown", 0.6, "model")], columns=["i", "j", "level", "confidence", "source"])
    root, acc, rejected = group_edges(L, e)
    assert root[0] == root[1] and root[2] == root[3] and root[0] != root[2] and rejected["type_conflict"] == 1
