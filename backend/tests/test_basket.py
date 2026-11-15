from datetime import date

import pytest

from app.database.models import Chain, DataSource, PriceObservation, Product, ProductGroup


@pytest.fixture()
def shop(db):
    chains = {n: Chain(name=n, chain_type="supermarket") for n in ("REWE", "Lidl", "ALDI", "Netto")}
    src = DataSource(name="s", source_type="dataset")
    gb, gm = ProductGroup(name="Butter"), ProductGroup(name="Milch")
    db.add_all([*chains.values(), src, gb, gm]); db.flush()

    def add(chain, name, g, q, unit, price, up, up_unit, level="exact"):
        p = Product(chain_id=chains[chain].id, name=name, name_normalized=name.lower(), package_quantity=q, package_unit=unit,
                    product_group_id=g.id, match_level=level, match_confidence=0.9)
        db.add(p); db.flush()
        db.add(PriceObservation(product_id=p.id, chain_id=p.chain_id, price=price, unit_price=up, unit_price_unit=up_unit,
                                observation_date=date(2026, 8, 1), source_id=src.id, region="X"))
        return p
    add("REWE", "Butter 250g", gb, 250, "g", 2.50, 10.0, "kg")
    add("Lidl", "Butter 250g", gb, 250, "g", 2.00, 8.0, "kg")
    add("ALDI", "Butter 1kg", gb, 1000, "g", 7.00, 7.0, "kg")
    add("Netto", "Butter", gb, None, None, 1.00, None, None, "same_product_size_unknown")     # size unknown
    add("REWE", "Milch 1l", gm, 1000, "ml", 1.20, 1.2, "l")
    add("Lidl", "Milch 1l", gm, 1000, "ml", 1.00, 1.0, "l")
    add("ALDI", "Milch 6 Stück", gm, 6, "piece", 3.00, 0.5, "piece")                          # other unit than the group's dominant one
    db.commit()
    return db


def post(client, lines):
    return client.post("/api/basket/compare", json={"lines": lines})


def chain(r, name):
    return next(c for c in r.json()["chains"] if c["chain"] == name)


def test_totals_quantities_and_ranking(client, shop):
    r = post(client, [{"query": "butter", "quantity": 2}, {"query": "milch", "quantity": 3}])
    assert r.status_code == 200
    lidl, rewe = chain(r, "Lidl"), chain(r, "REWE")
    assert lidl["total"] == 2 * 2.00 + 3 * 1.00 and rewe["total"] == 2 * 2.50 + 3 * 1.20     # shelf price x quantity
    assert (lidl["rank"], rewe["rank"]) == (1, 2) and r.json()["cheapest_chain"] == "Lidl"


def test_incomplete_chains_are_not_ranked_and_nothing_is_estimated(client, shop):
    r = post(client, [{"query": "butter", "quantity": 1}, {"query": "milch", "quantity": 1}])
    aldi = chain(r, "ALDI")                                    # milk only in another unit (pieces)
    assert aldi["complete"] is False and aldi["rank"] is None and aldi["total"] is None
    assert aldi["not_comparable"] == ["milch"] and aldi["partial_total"] == 7.00 + 3.00     # partial total is labelled partial
    netto = chain(r, "Netto")                                  # butter with unknown size, no milk
    assert netto["complete"] is False and netto["size_unknown"] == ["butter"] and netto["missing"] == ["milch"] and netto["rank"] is None
    assert [c["chain"] for c in r.json()["chains"] if c["rank"]] == ["Lidl", "REWE"]


def test_pack_size_warning(client, shop):
    r = post(client, [{"query": "butter", "quantity": 1}])
    assert any("Pack sizes differ" in w for w in r.json()["lines"][0]["warnings"])      # 250 g vs 1 kg


def test_group_id_and_product_id_lines(client, shop):
    gid = shop.query(ProductGroup).filter_by(name="Milch").one().id
    r = post(client, [{"product_group_id": gid, "quantity": 2}])
    assert chain(r, "Lidl")["total"] == 2.0
    pid = shop.query(Product).filter_by(name="Milch 1l", chain_id=shop.query(Chain).filter_by(name="REWE").one().id).one().id
    r = post(client, [{"product_id": pid, "quantity": 1}])
    assert chain(r, "REWE")["lines"][0]["product"]["id"] == pid


def test_empty_basket_unknown_query_and_bad_input(client, shop):
    assert post(client, []).status_code == 400
    r = post(client, [{"query": "xyzzy qwerty", "quantity": 1}])
    assert r.json()["chains"] == [] and r.json()["cheapest_chain"] is None and r.json()["lines"][0]["resolved"] == "not_found"
    assert post(client, [{"quantity": 1}]).status_code == 422                       # no target
    assert post(client, [{"query": "butter", "product_id": 1, "quantity": 1}]).status_code == 422
    assert post(client, [{"query": "butter", "quantity": 0}]).status_code == 422


def test_unknown_line_blocks_every_chain(client, shop):
    r = post(client, [{"query": "butter", "quantity": 1}, {"query": "xyzzy qwerty", "quantity": 1}])
    assert all(not c["complete"] for c in r.json()["chains"]) and r.json()["cheapest_chain"] is None
