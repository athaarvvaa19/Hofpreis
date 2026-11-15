from datetime import date

import pytest

from app.database.models import Chain, DataSource, PriceObservation, Product, ProductGroup, ProductMatch


@pytest.fixture()
def grouped(db):
    rewe, lidl, aldi = (Chain(name=n, chain_type="supermarket") for n in ("REWE", "Lidl", "ALDI"))
    src = DataSource(name="s", source_type="dataset")
    g = ProductGroup(name="Butter")
    db.add_all([rewe, lidl, aldi, src, g]); db.flush()
    mk = lambda ch, n, q, lvl, c: Product(chain_id=ch.id, name=n, name_normalized=n.lower(), package_quantity=q, package_unit="g" if q else None,  # noqa: E731
                                          product_group_id=g.id, match_level=lvl, match_confidence=c)
    a, b, c, d = (mk(rewe, "Butter 250g", 250, "exact", 1.0), mk(lidl, "Butter 250g", 250, "exact", 1.0),
                  mk(aldi, "Butter", None, "same_product_size_unknown", 0.7), mk(aldi, "Butter Joghurt Mix", 100, "similar_other_brand", 0.45))
    db.add_all([a, b, c, d]); db.flush()
    for p, price, up in ((a, 2.49, 9.96), (b, 2.29, 9.16), (c, 1.99, None), (d, 0.5, 5.0)):
        db.add(PriceObservation(product_id=p.id, chain_id=p.chain_id, price=price, unit_price=up, unit_price_unit="kg" if up else None,
                                observation_date=date(2026, 8, 1), source_id=src.id))
    db.add_all([ProductMatch(product_a_id=a.id, product_b_id=b.id, group_id=g.id, level="exact", confidence=1.0, source="ean"),
                ProductMatch(product_a_id=a.id, product_b_id=c.id, group_id=g.id, level="same_product_size_unknown", confidence=0.7, source="model")])
    db.commit()
    return dict(a=a.id, b=b.id, c=c.id)


def test_matches_endpoint_returns_level_and_confidence(client, grouped):
    r = client.get(f"/api/products/{grouped['a']}/matches").json()
    assert [m["level"] for m in r["matches"]] == ["exact", "same_product_size_unknown"]
    assert r["matches"][0]["confidence"] == 1.0 and r["matches"][0]["source"] == "ean"
    assert r["group"]["name"] == "Butter" and "prediction" in r["note"].lower() or "estimate" in r["note"].lower()


def test_compare_uses_group_ranks_known_sizes_and_shows_unknown_separately(client, grouped):
    r = client.get("/api/prices/compare", params={"q": "butter"}).json()
    assert r["mode"] == "group"
    ranked = [c for c in r["chains"] if c["cheapest_unit_price"] is not None]
    assert [c["chain"] for c in ranked] == ["Lidl", "REWE"] and ranked[0]["cheapest_unit_price"] == 9.16
    aldi = next(c for c in r["chains"] if c["chain"] == "ALDI")
    assert aldi["cheapest_unit_price"] is None and aldi["size_unknown"][0]["package_known"] is False   # shown, never ranked, no estimate
    assert r["size_unknown_count"] == 1
    assert all(c["cheapest"]["match_level"] for c in r["chains"])                                      # every result has a level
    assert [p["name"] for p in r["similar"]] == ["Butter Joghurt Mix"]                                 # weak links never ranked


def test_compare_falls_back_to_search_without_groups(client, seeded):
    r = client.get("/api/prices/compare", params={"q": "butter"}).json()
    assert r["mode"] == "search"


def test_flags_exposed_in_detail_compare_and_matches(client, grouped):
    d = client.get(f"/api/products/{grouped['a']}").json()
    assert d["flags"]["version"].startswith("flags-") and "different dates and regions" in d["flags"]["caveat"]
    assert d["flags"]["status"] == "not_enough_listings"          # a group of 3 comparable listings is below the minimum of 5
    c = client.get("/api/prices/compare", params={"q": "butter"}).json()
    assert all(ch["cheapest"]["flags"] is not None for ch in c["chains"])
    m = client.get(f"/api/products/{grouped['a']}/matches").json()
    assert all(x["product"]["flags"] is not None for x in m["matches"])
