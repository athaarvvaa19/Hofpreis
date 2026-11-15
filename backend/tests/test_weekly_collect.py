import pandas as pd

from app.data_collection.weekly_collect import parse_manual_rows


def _df(rows):
    return pd.DataFrame(rows, columns=["chain", "product", "ean", "size", "price", "date", "store"])


def test_valid_row_parsed_with_size_and_region():
    ok, bad = parse_manual_rows(_df([["REWE", "Butter", "4008400402222", "250 g", "2,39", "2026-11-10", "REWE Hof"]]))
    assert not bad and ok[0]["price"] == 2.39 and ok[0]["size"].quantity == 250 and ok[0]["region"] == "Hof"
    assert ok[0]["ean"] == "4008400402222"


def test_bad_rows_rejected_not_guessed():
    ok, bad = parse_manual_rows(_df([
        ["Lidl", "Milch", None, "1 l", "1.09", "", "Lidl Hof"],            # no date
        ["Lidl", "Milch", None, "1 l", "0", "2026-11-10", "Lidl Hof"],      # zero price
        ["Lidl", "Milch", None, "1 l", "abc", "2026-11-10", "Lidl Hof"],    # price not a number
        ["Lidl", "Milch", None, "1 l", "1.09", "2999-01-01", "Lidl Hof"],   # future date
    ]))
    assert ok == [] and len(bad) == 4


def test_invalid_ean_is_dropped_not_repaired():
    ok, _ = parse_manual_rows(_df([["ALDI", "Reis", "1234567890123", None, "1.29", "2026-11-10", None]]))
    assert ok[0]["ean"] is None and ok[0]["ean_dropped"]
