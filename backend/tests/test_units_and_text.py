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


# --- Sprint 2: failures found in real data (see app/ml/size_eval.py) -----------------
@pytest.mark.parametrize("name,qty,unit", [
    ("Pampers premium protection Windeln Gr. 3 Midi (6-10 kg) Monatsbox, 204 St", 204, "piece"),  # kg range is the baby's weight
    ("Pampers Windeln Gr. 0 Micro (<3 kg), 30 St", 30, "piece"),
    ("Pampers Windeln Gr. 7 (15+ kg) Monatsbox, 128 St", 128, "piece"),
    ("Freche Freunde Pancakes (4x2 Stück) ab 3 Jahren, 240 g", 240, "g"),            # trailing total wins
    ("Made Good Granola Bites (5 Stück), 120 g", 120, "g"),
    ("NIVEA Deo Roll-on (6x50 ml), 300 ml", 300, "ml"),
    ("ALDI FAIR Rohrzucker 1.49€ 500-g-Packung 1kg 2.98€", 500, "g"),               # hyphenated size, not the 1 kg price reference
    ("Rewe Pesto 1.89€ 1kg 7.40€", None, None),                                      # only a unit price: no package size
    ("Kinder Cards 128g, 5 Stück", 128, "g"),                                         # trailing piece count must not win over a weight
    ("Biscoteria Haselnussschnitte 8er-Pack", 8, "piece"),
])
def test_real_data_failures(name, qty, unit):
    s = parse_package_size(name)
    if qty is None:
        assert s is None
    else:
        assert (s.quantity, s.base_unit) == (qty, unit)


@pytest.mark.parametrize("name", [
    "Milsani Schlagsahne, 30 % Fett", "Milchquark 0,2 % Fett", "Bären Marke Milch 1,5 %",   # fat percentages
    "1x Aldi 04.26 Kidneybohnen", "Colorwaschmittel, 25 Wl", "Hansaplast 5mx2,5cm", "Kathi Weizenmehl Typ 405",
])
def test_not_a_size(name):
    assert parse_package_size(name) is None


@pytest.mark.parametrize("name,qty,unit", [("Cola 6 x 1,5 l", 9000, "ml"), ("Wasser 0,33l", 330, "ml"), ("Reis 2x125g", 250, "g")])
def test_multipack_and_decimal_forms(name, qty, unit):
    s = parse_package_size(name)
    assert (s.quantity, s.base_unit) == (qty, unit)


def test_chain_whitelist():
    from app.data_collection.common import canonical_chain
    assert canonical_chain("Aldi Süd") == ("ALDI", "discounter")
    assert canonical_chain("tegut") == ("tegut", "supermarket")
    assert canonical_chain("Müller") == ("Müller", "drugstore")
    for junk in ("Bayern", "Durstlöscher", "Garbe Industrial Real Es"):
        assert canonical_chain(junk) is None
