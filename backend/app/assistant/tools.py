"""Tools the shopping assistant can call. Every tool is read-only and goes through the same services as the REST API,
so the assistant can only say what the API would show. Outputs are compact dicts (only the fields an answer needs) and
always carry price date, region and source, so the model can state them.
"""
from __future__ import annotations

from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.database.models import Chain, DataSource, PriceObservation, Product
from app.schemas.basket import BasketIn, BasketLineIn
from app.schemas.products import ProductOut
from app.services.basket import basket_compare
from app.services.product_service import (_latest_prices, attach_flags, compare_by_chain, compare_by_group, group_info,
                                          product_history, product_matches, product_out, search_products)

DATA_CAVEAT = ("Prices come from open datasets (crowdsourced Open Prices, leaflet offers, dm website 2022-2026; one REWE "
               "market in Bavaria, 12 Dec 2024). None are Hof shelf prices. Matches across chains are model predictions.")

TOOLS: list[dict] = [
    {
        "name": "search_products",
        "description": "Fuzzy search of the product listings (German and English queries work, e.g. 'Butter', 'oat milk'). "
                       "Returns listings with their latest price, package size, unit price, chain, price date, region and source. "
                       "Use it to find product ids or to see what a chain sells.",
        "input_schema": {"type": "object", "properties": {
            "query": {"type": "string", "description": "product words, e.g. 'Vollmilch 1l' or 'nutella'"},
            "chain": {"type": "string", "description": "optional chain name filter, e.g. 'Lidl', 'REWE', 'ALDI'"},
            "limit": {"type": "integer", "description": "max results, 1-20 (default 8)"}},
            "required": ["query"], "additionalProperties": False},
    },
    {
        "name": "compare_prices",
        "description": "Cheapest listing per supermarket chain for one product, ranked by price per kg / l / piece. Compares inside "
                       "the predicted product group of the best search hit (mode 'group'), else by text search (mode 'search'). "
                       "Listings without a known size are listed but never ranked.",
        "input_schema": {"type": "object", "properties": {"query": {"type": "string", "description": "one product, e.g. 'butter'"}},
                         "required": ["query"], "additionalProperties": False},
    },
    {
        "name": "get_product",
        "description": "Details of one listing by id: latest price, deal / anomaly flags (experimental), price history and the same "
                       "or similar product at other chains with match level and confidence.",
        "input_schema": {"type": "object", "properties": {"product_id": {"type": "integer"}},
                         "required": ["product_id"], "additionalProperties": False},
    },
    {
        "name": "compare_basket",
        "description": "Total price of a shopping list per chain. Only chains that have every item with a known size are ranked; "
                       "missing items are listed, never estimated.",
        "input_schema": {"type": "object", "properties": {"items": {"type": "array", "maxItems": 20, "items": {
            "type": "object", "properties": {"query": {"type": "string"}, "quantity": {"type": "integer", "description": "packs, 1-99"}},
            "required": ["query"], "additionalProperties": False}}},
            "required": ["items"], "additionalProperties": False},
    },
    {
        "name": "dataset_info",
        "description": "What data the app has: number of products and prices, chains with product counts, data sources with "
                       "licences, date range, and the data caveats. Use for questions about coverage or where prices come from.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


def _price(p: ProductOut) -> dict:
    lp = p.latest_price
    d: dict[str, Any] = dict(id=p.id, name=p.name, chain=p.chain, package=p.package or "size unknown")
    if lp:
        d.update(price_eur=lp.price, unit_price=round(lp.unit_price, 2) if lp.unit_price else None, unit=lp.unit_price_unit,
                 price_date=str(lp.observation_date) if lp.observation_date else None, region=lp.region, source=lp.source,
                 promotion=lp.is_promotion)
    if p.match_level:
        d.update(match_level=p.match_level, match_confidence=p.match_confidence)
    if p.flags and p.flags.badges:
        d["flags"] = p.flags.badges
    return d


def search_products_tool(db: Session, query: str, chain: str | None = None, limit: int = 8) -> dict:
    limit = max(1, min(int(limit or 8), 20))
    terms, total, results = search_products(db, query, chain, limit)
    return dict(query=query, searched_terms=terms, total_matches=total, results=[_price(r) for r in results])


def compare_prices_tool(db: Session, query: str) -> dict:
    grouped = compare_by_group(db, query)
    if grouped:
        chains, group, _, similar = grouped
        attach_flags(db, [c.cheapest for c in chains if c.cheapest] + similar)
        mode, ginfo = "group", group_info(db, group.id)
    else:
        chains, similar, mode, ginfo = compare_by_chain(db, query), [], "search", None
        attach_flags(db, [c.cheapest for c in chains if c.cheapest])
    rows = []
    for c in chains:
        r = dict(chain=c.chain, ranked=c.cheapest_unit_price is not None, listings=c.matches)
        if c.cheapest:
            r["cheapest"] = _price(c.cheapest)
        rows.append(r)
    return dict(query=query, mode=mode, group=ginfo.name if ginfo else None, chains=rows[:12],
                similar_other_products=[_price(s) for s in similar[:4]],
                note="Ranked by unit price; unranked chains have no known package size. " + DATA_CAVEAT)


def get_product_tool(db: Session, product_id: int) -> dict:
    prod = db.scalar(select(Product).options(joinedload(Product.chain), joinedload(Product.category)).where(Product.id == int(product_id)))
    if prod is None:
        return dict(error=f"no product with id {product_id}")
    me = product_out(prod, _latest_prices(db, [prod.id]).get(prod.id))
    found, _ = product_matches(db, prod.id)
    attach_flags(db, [me] + [m.product for m in found[:8]])
    hist = product_history(db, prod.id)
    out = _price(me)
    out.update(brand=me.brand, category=me.category,
               flag_detail=None if me.flags is None else dict(badges=me.flags.badges, status=me.flags.status, baseline_median=me.flags.baseline_median,
                                                              baseline_listings=me.flags.baseline_n, caveat=me.flags.caveat),
               price_history=[dict(date=str(h.observation_date), price_eur=h.price, source=h.source, promotion=h.is_promotion) for h in hist[-10:]],
               history_points=len(hist),
               other_chains=[dict(**_price(m.product), level=m.level, confidence=m.confidence) for m in found[:8]])
    return out


def compare_basket_tool(db: Session, items: list[dict]) -> dict:
    lines = [BasketLineIn(query=str(i["query"])[:100], quantity=max(1, min(int(i.get("quantity") or 1), 99))) for i in items[:20] if i.get("query")]
    if not lines:
        return dict(error="the shopping list is empty")
    res = basket_compare(db, BasketIn(lines=lines))
    chains = []
    for c in res.chains[:8]:
        chains.append(dict(chain=c.chain, complete=c.complete, total_eur=c.total, rank=c.rank,
                           partial_total_eur=None if c.complete else c.partial_total, missing=c.missing, size_unknown=c.size_unknown,
                           price_dates=c.price_dates,
                           lines=[dict(item=res.lines[l.line_index].label, product=l.product.name if l.product else None, pack=l.pack,
                                       quantity=l.quantity, line_total_eur=l.line_total, status=l.status) for l in c.lines]))
    return dict(items=[dict(item=l.label, matched=l.resolved, group=l.group_name, warnings=l.warnings) for l in res.lines],
                cheapest_complete_chain=res.cheapest_chain, chains=chains, note=res.note)


def dataset_info_tool(db: Session) -> dict:
    chains = db.execute(select(Chain.name, func.count(Product.id)).outerjoin(Product, Product.chain_id == Chain.id)
                        .group_by(Chain.name).order_by(func.count(Product.id).desc())).all()
    sources = db.execute(select(DataSource.name, DataSource.licence, DataSource.coverage_note)).all()
    return dict(products=db.scalar(select(func.count(Product.id))), prices=db.scalar(select(func.count(PriceObservation.id))),
                oldest_price=str(db.scalar(select(func.min(PriceObservation.observation_date)))),
                newest_price=str(db.scalar(select(func.max(PriceObservation.observation_date)))),
                chains={n: c for n, c in chains},
                sources=[dict(name=n, licence=l, coverage=c) for n, l, c in sources], caveat=DATA_CAVEAT)


EXECUTORS: dict[str, Callable[..., dict]] = {
    "search_products": search_products_tool, "compare_prices": compare_prices_tool, "get_product": get_product_tool,
    "compare_basket": compare_basket_tool, "dataset_info": dataset_info_tool,
}


def run_tool(db: Session, name: str, args: dict) -> dict:
    fn = EXECUTORS.get(name)
    if fn is None:
        return dict(error=f"unknown tool {name}")
    try:
        return fn(db, **(args or {}))
    except TypeError as e:          # wrong / missing arguments from the model
        return dict(error=f"bad arguments for {name}: {e}")
