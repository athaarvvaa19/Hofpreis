"""Product search and price comparison.

Search: the query is normalised (umlauts folded), English words are expanded
to German, and products are ranked by trigram word-similarity in PostgreSQL.
Comparison: for each chain, the cheapest matching listing by unit price
(falling back to shelf price when no size is known).

Every price returned carries its date, scope, region and source, so the
frontend can show where a number comes from.
"""
from __future__ import annotations

from collections import Counter

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, joinedload

from app.database.models import Chain, PriceObservation, Product
from app.schemas.products import ChainSummary, PriceOut, ProductOut
from app.utils.text import expand_query
from app.utils.units import PackageSize

MIN_SIMILARITY = 0.45


def _latest_prices(db: Session, product_ids: list[int]) -> dict[int, PriceObservation]:
    if not product_ids:
        return {}
    ranked = (
        select(PriceObservation.id,
               func.row_number().over(partition_by=PriceObservation.product_id,
                                      order_by=PriceObservation.observation_date.desc().nulls_last()).label("rn"))
        .where(PriceObservation.product_id.in_(product_ids)).subquery()
    )
    rows = db.scalars(
        select(PriceObservation).options(joinedload(PriceObservation.source))
        .join(ranked, ranked.c.id == PriceObservation.id).where(ranked.c.rn == 1)
    ).all()
    return {p.product_id: p for p in rows}


def price_out(p: PriceObservation | None) -> PriceOut | None:
    if p is None:
        return None
    return PriceOut(price=p.price, unit_price=p.unit_price, unit_price_unit=p.unit_price_unit,
                    is_promotion=p.is_promotion, observation_date=p.observation_date,
                    price_scope=p.price_scope, region=p.region, source=p.source.name,
                    source_detail=p.source_detail, verification_status=p.verification_status)


def product_out(prod: Product, latest: PriceObservation | None, score: float | None = None) -> ProductOut:
    package = None
    if prod.package_quantity:
        package = PackageSize(prod.package_quantity, prod.package_unit, prod.package_approximate).display
        if prod.package_approximate:
            package = "ca. " + package
    return ProductOut(id=prod.id, name=prod.name, brand=prod.brand, ean=prod.ean, chain=prod.chain.name,
                      category=prod.category.name if prod.category else None, package=package,
                      image_url=prod.image_url, latest_price=price_out(latest),
                      score=round(score, 3) if score is not None else None)


def search_products(db: Session, query: str, chain: str | None = None, limit: int = 40,
                    offset: int = 0, grocery_only: bool = False) -> tuple[list[str], int, list[ProductOut]]:
    terms = expand_query(query)
    if not terms:
        return [], 0, []
    # best word-similarity across all expanded terms
    sims = [func.word_similarity(t, Product.name_normalized) for t in terms]
    score = func.greatest(*sims) if len(sims) > 1 else sims[0]
    cond = score >= MIN_SIMILARITY
    base = select(Product.id, score.label("score")).where(cond)
    if chain or grocery_only:
        base = base.join(Chain, Chain.id == Product.chain_id)
    if chain:
        base = base.where(func.lower(Chain.name) == chain.lower())
    if grocery_only:
        base = base.where(Chain.chain_type.in_(GROCERY_TYPES))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(base.order_by(text("score DESC"), func.length(Product.name), Product.id).limit(limit).offset(offset)).all()
    ids = [r.id for r in rows]
    prods = {p.id: p for p in db.scalars(select(Product).options(joinedload(Product.chain), joinedload(Product.category))
                                          .where(Product.id.in_(ids)))}
    latest = _latest_prices(db, ids)
    return terms, total or 0, [product_out(prods[r.id], latest.get(r.id), r.score) for r in rows]


GROCERY_TYPES = ("supermarket", "discounter")


def compare_by_chain(db: Session, query: str, pool: int = 300) -> list[ChainSummary]:
    """Drugstores are left out: comparisons are for groceries."""
    _, _, results = search_products(db, query, limit=pool, grocery_only=True)
    by_chain: dict[str, list[ProductOut]] = {}
    for r in results:
        if r.latest_price:
            by_chain.setdefault(r.chain, []).append(r)
    # Compare like with like: use the unit (kg / l / piece) most common among the
    # best-matching listings. Stops "100 sandwich bags" from winning a butter search
    # on price per piece. Proper product matching replaces this in Sprint 2-3.
    units = Counter(r.latest_price.unit_price_unit for r in results[:25]  # most relevant first
                    if r.latest_price and r.latest_price.unit_price is not None)
    dominant = units.most_common(1)[0][0] if units else None
    summaries = []
    for chain, items in by_chain.items():
        with_unit = [i for i in items if i.latest_price.unit_price is not None
                     and i.latest_price.unit_price_unit == dominant]
        if with_unit:
            best = min(with_unit, key=lambda i: i.latest_price.unit_price)
            summaries.append(ChainSummary(chain=chain, cheapest=best, cheapest_unit_price=best.latest_price.unit_price,
                                          unit=best.latest_price.unit_price_unit, matches=len(items)))
        else:
            # no package size known: show the most relevant listing, but do not
            # rank the chain, because shelf prices of different sizes are not comparable
            best = items[0]
            summaries.append(ChainSummary(chain=chain, cheapest=best, cheapest_unit_price=None, unit=None,
                                          matches=len(items)))
    summaries.sort(key=lambda s: (s.cheapest_unit_price is None, s.cheapest_unit_price or 0))
    return summaries


def product_history(db: Session, product_id: int) -> list[PriceOut]:
    rows = db.scalars(select(PriceObservation).options(joinedload(PriceObservation.source))
                      .where(PriceObservation.product_id == product_id)
                      .order_by(PriceObservation.observation_date)).all()
    return [price_out(r) for r in rows]
