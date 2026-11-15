import json

from app.data_collection.off_sizes import lookup_many, size_from_off


def test_size_from_quantity_text_and_numeric_fallback():
    assert size_from_off({"quantity": "500 g"}).quantity == 500
    assert size_from_off({"quantity": "", "product_quantity": 330, "product_quantity_unit": "ml"}).quantity == 330
    assert size_from_off({"quantity": "n/a"}) is None
    assert size_from_off(None) is None


def test_lookup_is_cached_and_resumable(tmp_path):
    cache = tmp_path / "c.jsonl"
    calls = []

    def fake(ean):
        calls.append(ean)
        if ean == "boom":
            raise OSError("network")
        return {"ean": ean, "found": True, "product": {"quantity": "1 l"}}

    lookup_many(["a", "b", "boom"], cache, fetcher=fake, sleep=lambda s: None)
    assert calls == ["a", "b", "boom"]           # network error is not cached ...
    calls.clear()
    out = lookup_many(["a", "b", "boom"], cache, fetcher=fake, sleep=lambda s: None)
    assert calls == ["boom"]                      # ... so only it is retried
    assert set(out) == {"a", "b"}
    assert len(cache.read_text().splitlines()) == 2 and json.loads(cache.read_text().splitlines()[0])["ean"] == "a"
