"""Text normalisation and English→German grocery vocabulary for search."""
from __future__ import annotations

import re
import unicodedata

_UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})


def normalize(text: str | None) -> str:
    """Lower-case, fold umlauts and accents, drop punctuation.

    'Roma-Tomaten 500g' -> 'roma tomaten 500g'; 'Käse', 'Kaese' and 'Kase' -> 'kase'.
    Applied to stored product names and to search queries alike, so a student
    typing without umlauts still finds the product.
    """
    if not text:
        return ""
    t = text.lower().translate(_UMLAUTS)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = re.sub(r"([aou])e", r"\1", t)  # 'kaese' -> 'kase', matching the folded umlaut
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# English search words -> German terms that appear in product names.
# Kept deliberately to everyday groceries; extended as the app grows.
EN_DE: dict[str, list[str]] = {
    "tomato": ["tomate"], "tomatoes": ["tomate"], "cherry tomatoes": ["cherrytomate", "cherry romatomate"],
    "potato": ["kartoffel"], "potatoes": ["kartoffel"],
    "onion": ["zwiebel"], "onions": ["zwiebel"], "garlic": ["knoblauch"],
    "carrot": ["moehre", "karotte"], "carrots": ["moehre", "karotte"],
    "cucumber": ["gurke"], "pepper": ["paprika"], "bell pepper": ["paprika"],
    "mushroom": ["champignon"], "mushrooms": ["champignon"], "spinach": ["spinat"],
    "lettuce": ["salat"], "cabbage": ["kohl"], "ginger": ["ingwer"], "lemon": ["zitrone"],
    "apple": ["apfel"], "apples": ["apfel"], "banana": ["banane"], "bananas": ["banane"],
    "orange": ["orange"], "grapes": ["traube"], "strawberries": ["erdbeere"],
    "milk": ["milch"], "whole milk": ["vollmilch"], "oat milk": ["haferdrink"],
    "butter": ["butter"], "cheese": ["kaese"], "yogurt": ["joghurt"], "yoghurt": ["joghurt"],
    "cream": ["sahne"], "quark": ["quark"], "eggs": ["eier"], "egg": ["eier"],
    "bread": ["brot"], "toast": ["toast"], "rolls": ["broetchen"], "flour": ["mehl"],
    "rice": ["reis"], "basmati rice": ["basmati"], "pasta": ["nudeln", "pasta"], "noodles": ["nudeln"],
    "lentils": ["linsen"], "chickpeas": ["kichererbsen"], "beans": ["bohnen"],
    "oil": ["oel"], "olive oil": ["olivenoel"], "sunflower oil": ["sonnenblumenoel"],
    "sugar": ["zucker"], "salt": ["salz"], "honey": ["honig"], "jam": ["konfituere", "marmelade"],
    "chicken": ["haehnchen", "huhn"], "chicken breast": ["haehnchenbrust"], "beef": ["rind"],
    "pork": ["schwein"], "minced meat": ["hackfleisch"], "fish": ["fisch"], "salmon": ["lachs"],
    "tuna": ["thunfisch"], "sausage": ["wurst"], "ham": ["schinken"],
    "water": ["wasser"], "juice": ["saft"], "coffee": ["kaffee"], "tea": ["tee"], "beer": ["bier"],
    "chocolate": ["schokolade"], "chips": ["chips"], "cereal": ["cerealien", "muesli"],
    "frozen": ["tiefkuehl"], "organic": ["bio"], "toilet paper": ["toilettenpapier"],
    "detergent": ["waschmittel"], "dish soap": ["spuelmittel"], "soap": ["seife"],
}


def _key(text: str) -> str:
    """Lower-case, punctuation-free form used only for dictionary lookups."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def expand_query(query: str) -> list[str]:
    """Return the normalised query plus German equivalents for English words."""
    q = normalize(query)
    k = _key(query)
    terms = [q] if q else []
    if k in EN_DE:
        terms += [normalize(t) for t in EN_DE[k]]
    else:
        # translate word by word, e.g. "organic milk" -> "bio milch"
        words = [normalize(EN_DE[w][0]) if w in EN_DE else normalize(w) for w in k.split()]
        translated = " ".join(words)
        if translated != q:
            terms.append(translated)
    seen, out = set(), []
    for t in terms:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def clean_ean(value) -> str | None:
    """Return a valid EAN/GTIN (8, 12, 13 or 14 digits with a correct check digit), else None.

    Source data contains malformed barcodes (e.g. 22-digit strings); keeping them
    would create false matches, so they are dropped rather than repaired.
    """
    if value is None:
        return None
    s = str(value).strip().split(".")[0]
    if not s.isdigit() or len(s) not in (8, 12, 13, 14):
        return None
    digits = [int(c) for c in s]
    check = digits.pop()
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits)))
    return s if (10 - total % 10) % 10 == check else None
