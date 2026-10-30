"""Package-size parsing and unit-price normalisation.

German retail labels write sizes in many ways: "500g", "0,5 l", "2x125g",
"1 Stück ca. 200 g (1 kg = 2,29 €)", "Waschmittel, 50 g". This module turns
them into a base quantity (grams, millilitres or pieces) so prices can be
compared per kilogram, per litre or per piece.

Nothing here invents a size: if no size can be read, the result is None and
the unit price stays empty.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# unit -> (base unit, multiplier to base)
_UNITS = {
    "kg": ("g", 1000.0), "g": ("g", 1.0), "gr": ("g", 1.0), "gramm": ("g", 1.0),
    "l": ("ml", 1000.0), "ltr": ("ml", 1000.0), "liter": ("ml", 1000.0),
    "cl": ("ml", 10.0), "ml": ("ml", 1.0),
    "stück": ("piece", 1.0), "stk": ("piece", 1.0), "st": ("piece", 1.0),
}
_NUM = r"(\d+(?:[.,]\d+)?)"
_UNIT_RE = r"(kg|gramm|gr|g|liter|ltr|cl|ml|l|stück|stk|st)\b"
_MULTI = re.compile(rf"(\d+)\s*[x×]\s*{_NUM}\s*{_UNIT_RE}", re.I)
_SINGLE = re.compile(rf"{_NUM}\s*{_UNIT_RE}", re.I)
_CA = re.compile(rf"ca\.?\s*{_NUM}\s*{_UNIT_RE}", re.I)
# a reference unit price printed by the retailer, e.g. "(1 kg = 2,29 €)"
_REF = re.compile(r"1\s*(kg|l)\s*=\s*(\d+(?:[.,]\d+)?)\s*€", re.I)


def _num(s: str) -> float:
    return float(s.replace(",", "."))


@dataclass(frozen=True)
class PackageSize:
    quantity: float        # in base units
    base_unit: str         # "g", "ml" or "piece"
    approximate: bool = False  # e.g. "ca. 200 g" for loose produce

    @property
    def display(self) -> str:
        q, u = self.quantity, self.base_unit
        if u == "g" and q >= 1000:
            return f"{q / 1000:g} kg"
        if u == "ml" and q >= 1000:
            return f"{q / 1000:g} l"
        return f"{q:g} {'pc' if u == 'piece' else u}"


def parse_package_size(text: str | None) -> PackageSize | None:
    """Return the package size found in a label or product name, or None."""
    if not text or not isinstance(text, str):
        return None
    t = text.lower()
    # "1 Stück ca. 200 g": loose produce sold per piece with an approximate weight
    ca = _CA.search(t)
    if ca and "stück" in t:
        base, mult = _UNITS[ca.group(2)]
        return PackageSize(_num(ca.group(1)) * mult, base, approximate=True)
    m = _MULTI.search(t)
    if m:
        base, mult = _UNITS[m.group(3)]
        return PackageSize(int(m.group(1)) * _num(m.group(2)) * mult, base)
    m = _SINGLE.search(t)
    if m:
        base, mult = _UNITS[m.group(2)]
        qty = _num(m.group(1)) * mult
        if qty > 0:
            return PackageSize(qty, base)
    return None


def reference_unit_price(text: str | None) -> tuple[float, str] | None:
    """Read a retailer-printed unit price such as '(1 kg = 2,29 €)'."""
    if not text or not isinstance(text, str):
        return None
    m = _REF.search(text)
    if not m:
        return None
    return _num(m.group(2)), ("kg" if m.group(1).lower() == "kg" else "l")


def unit_price(price: float, size: PackageSize | None) -> tuple[float, str] | None:
    """Price per kg, per l or per piece, rounded to the cent."""
    if size is None or size.quantity <= 0 or price is None:
        return None
    if size.base_unit == "g":
        return round(price / size.quantity * 1000, 2), "kg"
    if size.base_unit == "ml":
        return round(price / size.quantity * 1000, 2), "l"
    return round(price / size.quantity, 2), "piece"
