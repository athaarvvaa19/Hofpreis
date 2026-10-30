"""Unit tests for size parsing, unit prices, normalisation and barcode checks.

Run from backend/:  python -m pytest -q
"""
import pytest

from app.utils.text import clean_ean, expand_query, normalize
from app.utils.units import parse_package_size, reference_unit_price, unit_price


@pytest.mark.parametrize("label,qty,unit", [
    ("500g (1 kg = 1,70 €)", 500, "g"),
    ("1kg", 1000, "g"),
    ("0,50l (1 l = 19,98 €)", 500, "ml"),
    ("330ml", 330, "ml"),
    ("2x125g (1 kg = 6,36 €)", 250, "g"),
    ("fit Spülmittel Original, 635 ml", 635, "ml"),
    ("Salatgurke 1 Stück", 1, "piece"),
])
def test_parse_package_size(label, qty, unit):
    size = parse_package_size(label)
    assert size is not None
    assert size.quantity == pytest.approx(qty)
    assert size.base_unit == unit


def test_loose_produce_is_marked_approximate():
    size = parse_package_size("1 Stück ca. 200 g (1 kg = 2,29 €)")
    assert size.quantity == 200 and size.base_unit == "g" and size.approximate


def test_no_size_returns_none_instead_of_guessing():
    assert parse_package_size("Baresa Gehackte Tomaten") is None
    assert unit_price(0.65, None) is None


def test_unit_price():
    assert unit_price(1.49, parse_package_size("500g")) == (2.98, "kg")
    assert unit_price(0.99, parse_package_size("1l")) == (0.99, "l")


def test_reference_unit_price():
    assert reference_unit_price("250g (1 kg = 6,76 €)") == (6.76, "kg")
    assert reference_unit_price("1kg") is None


def test_normalize_folds_umlauts_both_ways():
    assert normalize("Käse") == normalize("Kaese") == normalize("Kase") == "kase"
    assert normalize("Roma-Tomaten 500g") == "roma tomaten 500g"


def test_expand_query_translates_english():
    assert "tomate" in expand_query("tomatoes")
    assert "bio milch" in expand_query("organic milk")
    assert expand_query("") == []


def test_clean_ean():
    assert clean_ean("4061458016988") == "4061458016988"
    assert clean_ean("27230923") == "27230923"
    assert clean_ean("9742600228820150001331") is None   # wrong length
    assert clean_ean("4061458016989") is None            # wrong check digit
