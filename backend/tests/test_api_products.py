def test_product_detail_has_latest_price_with_provenance(client, seeded):
    r = client.get(f"/api/products/{seeded['p1']}")
    assert r.status_code == 200
    body = r.json()
    assert body["chain"] == "REWE" and body["package"] == "250 g"
    lp = body["latest_price"]
    assert lp["price"] == 2.39 and lp["observation_date"] == "2026-03-01" and lp["region"] == "Bavaria" and lp["source"] == "test-source"


def test_product_not_found(client, seeded):
    assert client.get("/api/products/99999").status_code == 404


def test_history_lists_every_dated_price(client, seeded):
    h = client.get(f"/api/products/{seeded['p1']}/history").json()
    assert sorted(x["price"] for x in h) == [2.19, 2.39]
    assert all(x["observation_date"] for x in h)


def test_history_single_price_product(client, seeded):
    h = client.get(f"/api/products/{seeded['p2']}/history").json()
    assert len(h) == 1 and h[0]["price"] == 1.89


def test_history_unknown_product_is_empty_or_404(client, seeded):
    r = client.get("/api/products/99999/history")
    assert r.status_code in (200, 404)
