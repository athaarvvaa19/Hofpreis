import pandas as pd

from app.ml.pairs import assign_splits, build_pairs, check_no_leakage


def _listings():
    rows, lid = [], 0
    chains = ["REWE", "Lidl", "Netto"]
    for k in range(60):
        ean = f"40000000{k:04d}"[:12]
        for c in chains[: 2 + k % 2]:
            rows.append(dict(listing_id=lid, chain=c, name=f"Produkt {k} {c}", name_normalized=f"produkt {k} xyz",
                             brand=None, ean=ean, category=None, size_qty=500.0, size_unit="g", price=1.0,
                             price_date=pd.Timestamp("2026-01-01"), source="s", sub_source="s"))
            lid += 1
    return pd.DataFrame(rows)


def test_split_is_deterministic_and_by_ean():
    eans = [f"{i:013d}" for i in range(200)]
    assert assign_splits(eans) == assign_splits(list(reversed(eans)))
    assert set(assign_splits(eans).values()) == {"train", "val", "test"}


def test_pairs_have_no_leakage_and_correct_labels():
    p = build_pairs(_listings())
    check_no_leakage(p)
    assert (p[p.label == 1].a_ean == p[p.label == 1].b_ean).all()
    assert (p[p.label == 0].a_ean != p[p.label == 0].b_ean).all()
    assert (p.a_chain != p.b_chain).all()
    assert len(p[["a_listing_id", "b_listing_id"]].drop_duplicates()) == len(p)


def test_pairs_reproducible():
    l = _listings()
    assert build_pairs(l).equals(build_pairs(l))
