"""Coarse product-type taxonomy used as a link constraint in build_groups.

A model-based link between two listings is only allowed if both have a known product type and the types are
compatible. The type comes from the source category when it is informative, else from the head noun of the name
(German compounds end in their head noun: "Vollmilch" -> milch, "Sonnencreme" -> sonnen). This is what stops "Hohes C
juice" being grouped with "Odol toothpaste", or sun cream with face cream.

type = (parent, sub); sub may be None ("only the parent is known"). Two types are compatible if their parents are equal
and the subs are equal or one is None. `food_any` / `nonfood_any` (e.g. category "Lebensmittel", "Haus & Freizeit")
are compatible with every food / non-food parent. Unknown type (None) is never compatible: no shared type, no link.
Same valid EAN links are exempt (the barcode is certain).
"""
from __future__ import annotations

import re

from app.utils.text import normalize

FOOD = {"beverage", "dairy", "sweets", "bread", "pantry", "meat_fish", "produce", "food_any"}
NONFOOD = {"care", "baby", "household", "pet", "nonfood_any"}

# (parent, sub) -> head-noun keywords (plain German; normalised below). Keywords of <= 4 characters must equal the token.
LEXICON: dict[tuple[str, str], list[str]] = {
    ("beverage", "water"): ["wasser", "mineralwasser", "sprudel"],
    ("beverage", "juice"): ["saft", "nektar", "smoothie", "schorle"],
    ("beverage", "softdrink"): ["limonade", "cola", "fanta", "sprite", "brause", "energydrink", "eistee", "getrank"],
    ("beverage", "beer"): ["bier", "pils", "radler"],
    ("beverage", "wine"): ["wein", "sekt", "prosecco", "rotwein", "weisswein", "cremant", "champagner"],
    ("beverage", "spirits"): ["whisky", "whiskey", "wodka", "vodka", "gin", "likor", "rum", "cognac", "schnaps", "cocktail", "cocktails"],
    ("beverage", "coffee"): ["kaffee", "espresso", "kapseln", "cappuccino"],
    ("beverage", "tea"): ["tee", "tees"],
    ("dairy", "milk"): ["milch", "sahne", "kondensmilch", "buttermilch", "kefir"],
    ("dairy", "cheese"): ["kase", "cheese", "mozzarella", "gouda", "camembert", "frischkase", "parmesan", "feta", "emmentaler", "obazda"],
    ("dairy", "yoghurt"): ["joghurt", "jogurt", "quark", "skyr", "pudding", "dessert", "almighurt", "fruchtzwerge"],
    ("dairy", "butter"): ["butter", "margarine", "butterschmalz"],
    ("dairy", "eggs"): ["eier", "ei"],
    ("sweets", "chocolate"): ["schokolade", "schokoladen", "schoko", "praline", "pralinen", "pralines", "riegel", "kakao"],
    ("sweets", "biscuit"): ["kekse", "keks", "waffeln", "waffel", "geback", "cookies", "kuchen", "lebkuchen"],
    ("sweets", "snack"): ["chips", "knabber", "cracker", "salzstangen", "popcorn", "nusse", "erdnusse"],
    ("sweets", "icecream"): ["eis", "speiseeis", "eiscreme"],
    ("sweets", "candy"): ["bonbons", "konfekt", "gummibarchen", "fruchtgummi", "lakritz", "kaugummi", "bonbon"],
    ("bread", "bread"): ["brot", "brotchen", "toast", "baguette", "brezel", "ciabatta", "knackebrot"],
    ("bread", "cereal"): ["musli", "haferflocken", "cornflakes", "cerealien", "porridge", "granola", "flocken"],
    ("bread", "spread"): ["marmelade", "konfituren", "konfiture", "honig", "aufstrich", "nutella", "nougatcreme", "brotaufstrich"],
    ("pantry", "pasta"): ["nudeln", "nudel", "spaghetti", "pasta", "penne", "spatzle", "tortellini", "fusilli", "makkaroni", "lasagne"],
    ("pantry", "pizza"): ["pizza", "flammkuchen"],
    ("pantry", "rice"): ["reis", "couscous", "bulgur", "risotto"],
    ("pantry", "sauce"): ["sosse", "sauce", "ketchup", "dressing", "dip", "pesto", "senf", "mayonnaise", "essig", "sossen"],
    ("pantry", "soup"): ["suppe", "eintopf", "terrine", "brühe", "bruhe", "fix"],
    ("pantry", "canned"): ["konserve", "konserven", "bohnen", "mais", "linsen", "kichererbsen", "tomaten", "tomate"],
    ("pantry", "baking"): ["mehl", "zucker", "backmischung", "hefe", "backpulver", "salz", "gewurz", "gewurze", "ol", "olivenol"],
    ("meat_fish", "meat"): ["fleisch", "wurst", "schinken", "bacon", "hahnchen", "salami", "hack", "steak", "lyoner", "speck", "bratwurst", "aufschnitt"],
    ("meat_fish", "fish"): ["fisch", "lachs", "thunfisch", "hering", "garnelen", "filet", "filets", "meeresfruchte", "forelle"],
    ("produce", "fruit"): ["obst", "apfel", "apfel", "banane", "bananen", "orange", "orangen", "trauben", "beeren", "fruchte", "zitrone", "birne"],
    ("produce", "vegetable"): ["gemuse", "kartoffel", "kartoffeln", "zwiebeln", "karotten", "gurke", "salat", "paprika", "champignons", "kohl"],
    ("care", "sun"): ["sonnencreme", "sonnenmilch", "sonnenfluid", "sonnenspray", "sonnenlotion", "sonnenschutz", "sun"],
    ("care", "oral"): ["zahnpasta", "zahncreme", "mundspulung", "zahnburste", "zahnseide", "zahngesundheit"],
    ("care", "hair"): ["shampoo", "spulung", "haarpflege", "haarfarbe", "haarspray", "conditioner"],
    ("care", "body"): ["duschgel", "seife", "deo", "creme", "lotion", "handcreme", "flussigseife", "duschseife", "deospray", "rasur", "rasierer"],
    ("baby", "diaper"): ["windeln", "pants", "windel", "feuchttucher"],
    ("baby", "babyfood"): ["babynahrung", "anfangsmilch", "folgemilch", "brei", "quetschie"],
    ("household", "laundry"): ["waschmittel", "weichspuler", "waschpulver", "colorwaschmittel", "vollwaschmittel", "pods", "feinwaschmittel"],
    ("household", "dish"): ["spulmittel", "geschirrspuler", "tabs", "spulmaschinentabs", "reiniger", "allesreiniger"],
    ("household", "paper"): ["toilettenpapier", "kuchenrolle", "taschentucher", "servietten", "kuchenpapier"],
    ("household", "batteries"): ["batterien", "batterie", "akku"],
    ("pet", "pet"): ["katzenfutter", "hundefutter", "katzenstreu", "tierfutter", "futter", "snack"],
}
_NORM = {k: [normalize(w) for w in ws] for k, ws in LEXICON.items()}
_TOKEN = re.compile(r"[a-z0-9]+")

# category (lower case) -> type. Coarse REWE categories give only a parent; dm's category is the search word it was found with.
CATEGORY: dict[str, tuple[str, str | None]] = {
    # coarse shop categories are unreliable ("Kinder Maxi King" is filed under dairy, "Lambertz" under bread), so they only
    # tell food from non-food. The head noun of the name decides when it has a hit (see product_type).
    "getranke & genussmittel": ("food_any", None), "susses & salziges": ("food_any", None), "drogerie & kosmetik": ("nonfood_any", None),
    "fertiggerichte & konserven": ("food_any", None), "international": ("food_any", None), "kase, eier & molkerei": ("food_any", None),
    "brot, cerealien & aufstriche": ("food_any", None), "ole, sossen & gewurze": ("food_any", None), "kuche & haushalt": ("nonfood_any", None),
    "kochen & backen": ("food_any", None), "fleisch & fisch": ("food_any", None), "tiefkuhlkost": ("food_any", None),
    "tierbedarf": ("pet", "pet"), "kaffee, tee & kakao": ("food_any", None), "babybedarf": ("nonfood_any", None), "haus & freizeit": ("nonfood_any", None),
    "obst & gemuse": ("food_any", None), "vegane vielfalt": ("food_any", None), "regional": ("food_any", None),
    # crowdsourced (Open Food Facts style) categories
    "condiments": ("food_any", None), "lebensmittel": ("food_any", None), "plant based foods and beverages": ("food_any", None),
    "snacks": ("food_any", None), "beverages and beverages preparations": ("beverage", None), "dietary supplements": ("nonfood_any", None),
    "non food products": ("nonfood_any", None), "veganes": ("food_any", None), "dairies": ("dairy", None),
    "meats and their products": ("meat_fish", None), "seafood": ("meat_fish", None), "meals": ("food_any", None), "desserts": ("food_any", None),
    "breakfasts": ("food_any", None), "frozen foods": ("food_any", None), "canned foods": ("food_any", None), "spreads": ("food_any", None),
    "sandwiches": ("food_any", None), "farming products": ("food_any", None), "meat alternatives": ("food_any", None),
    # dm: the "category" is the search word the product was found with (informative only when the name has no hit)
    "spulmittel": ("household", "dish"), "wasser": ("beverage", "water"), "sonnencreme": ("care", "sun"), "windeln": ("baby", "diaper"),
    "zahnpasta": ("care", "oral"), "tee": ("beverage", "tea"), "creme": ("care", "body"), "duschgel": ("care", "body"), "shampoo": ("care", "hair"),
    "deo": ("care", "body"), "waschmittel": ("household", "laundry"), "saft": ("beverage", "juice"), "babynahrung": ("baby", "babyfood"),
    "schokolade": ("sweets", "chocolate"), "haferflocken": ("bread", "cereal"), "musli": ("bread", "cereal"), "kaffee": ("beverage", "coffee"),
    "kuchenrolle": ("household", "paper"), "duschseife": ("care", "body"), "seife": ("care", "body"), "toilettenpapier": ("household", "paper"),
    "waschpulver": ("household", "laundry"),
}

CATEGORY = {normalize(k): v for k, v in CATEGORY.items()}   # normalize() drops punctuation: "Drogerie & Kosmetik" -> "drogerie kosmetik"


def _hit(norm_text: str) -> tuple[str, str] | None:
    """Type from the LAST token that hits a keyword (German head nouns come last); the longest keyword wins at one position
    ("sonnencreme" is sun care, not body "creme"). Keywords of <= 3 characters must equal the token."""
    best, pos, best_len = None, -1, 0
    toks = _TOKEN.findall(norm_text or "")
    for i, t in enumerate(toks):
        for key, words in _NORM.items():
            for w in words:
                if (len(w) <= 3 and t == w) or (len(w) > 3 and t.endswith(w) and not t.endswith("schwein")):
                    if i > pos or (i == pos and len(w) > best_len):
                        best, pos, best_len = key, i, len(w)
    return best


def compatible(a: tuple[str, str | None] | None, b: tuple[str, str | None] | None) -> bool:
    if a is None or b is None:
        return False
    if a[0] == b[0]:
        return a[1] is None or b[1] is None or a[1] == b[1]
    if a[0] == "food_any":
        return b[0] in FOOD
    if b[0] == "food_any":
        return a[0] in FOOD
    if a[0] == "nonfood_any":
        return b[0] in NONFOOD
    if b[0] == "nonfood_any":
        return a[0] in NONFOOD
    return False


def product_type(category: str | None, name_normalized: str) -> tuple[str, str | None] | None:
    """Type from the head noun of the name; if the name has no hit, from the source category; else unknown (None)."""
    name_t = _hit(name_normalized)
    if name_t:
        return name_t
    cat = normalize(category) if isinstance(category, str) and category else None
    if not cat:
        return None
    return CATEGORY.get(cat) or _hit(cat)                  # marktguru-style fine categories ("Käse", "Rotweine", ...)
