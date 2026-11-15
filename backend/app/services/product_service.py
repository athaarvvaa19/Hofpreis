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

from app.database.models import Chain, PriceObservation, Product, ProductGroup, ProductMatch
from dataclasses import asdict

from app.schemas.products import ChainSummary, FlagOut, GroupInfo, MatchOut, PriceOut, ProductOut
from app.services import flags as flagmod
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
                      score=round(score, 3) if score is not None else None,
                      package_known=bool(prod.package_quantity and prod.package_unit),
                      product_group_id=prod.product_group_id, match_level=prod.match_level,
                      match_confidence=prod.match_confidence)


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
        unknown = [i for i in items if not i.package_known][:3]
        if with_unit:
            best = min(with_unit, key=lambda i: i.latest_price.unit_price)
            summaries.append(ChainSummary(chain=chain, cheapest=best, cheapest_unit_price=best.latest_price.unit_price,
                                          unit=best.latest_price.unit_price_unit, matches=len(items), size_unknown=unknown))
        else:
            # no package size known: show the most relevant listing, but do not
            # rank the chain, because shelf prices of different sizes are not comparable
            best = items[0]
            summaries.append(ChainSummary(chain=chain, cheapest=best, cheapest_unit_price=None, unit=None,
                                          matches=len(items), size_unknown=unknown))
    summaries.sort(key=lambda s: (s.cheapest_unit_price is None, s.cheapest_unit_price or 0))
    return summaries


def product_history(db: Session, product_id: int) -> list[PriceOut]:
    rows = db.scalars(select(PriceObservation).options(joinedload(PriceObservation.source))
                      .where(PriceObservation.product_id == product_id)
                      .order_by(PriceObservation.observation_date)).all()
    return [price_out(r) for r in rows]


NOTE_GROUP = ("Listings are grouped by a model prediction (match level and confidence are shown on every result); "
              "a match is an estimate, not a fact. Only listings with a known size are ranked, by price per kg / l / piece.")


def group_info(db: Session, group_id: int | None) -> GroupInfo | None:
    if group_id is None:
        return None
    g = db.get(ProductGroup, group_id)
    if g is None:
        return None
    n = db.scalar(select(func.count()).select_from(Product).where(Product.product_group_id == group_id))
    return GroupInfo(id=g.id, name=g.name, name_en=g.name_en, members=n or 0)


def _products_out(db: Session, ids: list[int]) -> dict[int, ProductOut]:
    prods = {p.id: p for p in db.scalars(select(Product).options(joinedload(Product.chain), joinedload(Product.category))
                                          .where(Product.id.in_(ids)))}
    latest = _latest_prices(db, ids)
    return {i: product_out(prods[i], latest.get(i)) for i in ids if i in prods}


def product_matches(db: Session, product_id: int) -> tuple[list[MatchOut], int | None]:
    """Direct links of one listing to listings of other chains (rows of product_matches)."""
    rows = db.scalars(select(ProductMatch).where((ProductMatch.product_a_id == product_id) | (ProductMatch.product_b_id == product_id))).all()
    others = {(r.product_b_id if r.product_a_id == product_id else r.product_a_id): r for r in rows}
    outs = _products_out(db, list(others))
    order = {"exact": 0, "same_product_size_unknown": 1, "same_variant_other_size": 2, "similar_other_brand": 3}
    res = [MatchOut(product=outs[i], level=r.level, confidence=r.confidence, source=r.source) for i, r in others.items() if i in outs]
    res.sort(key=lambda m: (order.get(m.level, 9), -m.confidence, m.product.chain))
    return res, (rows[0].group_id if rows else None)


CORE_LEVELS = ('exact', 'same_product_size_unknown', 'same_variant_other_size')


def chains_for_group(db: Session, group_id: int, anchor_id: int | None = None) -> tuple[list[ChainSummary], list[ProductOut]]:
    """Per-chain summary inside one predicted group: cheapest confident member per chain by unit price in the group's
    dominant unit; listings with unknown size are shown separately and never ranked. Weaker "similar" links are returned
    separately. Returns (summaries, similar)."""
    ids = list(db.scalars(select(Product.id).join(Chain, Chain.id == Product.chain_id)
                          .where(Product.product_group_id == group_id, Chain.chain_type.in_(GROCERY_TYPES))))
    allm = [m for m in _products_out(db, ids).values() if m.latest_price]
    # only confident links are ranked; "similar product" links are listed separately
    members = [m for m in allm if m.match_level in CORE_LEVELS or m.id == anchor_id]
    similar = sorted((m for m in allm if m not in members), key=lambda m: -(m.match_confidence or 0))[:8]
    units = Counter(m.latest_price.unit_price_unit for m in members if m.latest_price.unit_price is not None and m.package_known)
    dominant = units.most_common(1)[0][0] if units else None
    by_chain: dict[str, list[ProductOut]] = {}
    for m in members:
        by_chain.setdefault(m.chain, []).append(m)
    summaries = []
    for chain, items in by_chain.items():
        ranked = [i for i in items if i.package_known and i.latest_price.unit_price is not None and i.latest_price.unit_price_unit == dominant]
        unknown = [i for i in items if not i.package_known]
        if ranked:
            best = min(ranked, key=lambda i: i.latest_price.unit_price)
            summaries.append(ChainSummary(chain=chain, cheapest=best, cheapest_unit_price=best.latest_price.unit_price,
                                          unit=dominant, matches=len(items), size_unknown=unknown[:3]))
        else:
            best = unknown[0] if unknown else items[0]
            summaries.append(ChainSummary(chain=chain, cheapest=best, cheapest_unit_price=None, unit=None,
                                          matches=len(items), size_unknown=unknown[:3]))
    summaries.sort(key=lambda s: (s.cheapest_unit_price is None, s.cheapest_unit_price or 0))
    return summaries, similar


def compare_by_group(db: Session, query: str, pool: int = 300) -> tuple[list[ChainSummary], ProductGroup | None, int | None, list[ProductOut]] | None:
    """Compare inside the predicted product group of the best-matching search result. None if no group applies."""
    _, _, results = search_products(db, query, limit=pool, grocery_only=True)
    anchor = next((r for r in results[:10] if r.product_group_id and r.latest_price), None)
    if anchor is None:
        return None
    summaries, similar = chains_for_group(db, anchor.product_group_id, anchor.id)
    return summaries, db.get(ProductGroup, anchor.product_group_id), anchor.id, similar


def attach_flags(db: Session, products: list[ProductOut]) -> None:
    """Set .flags on each product (deal / anomaly badges, see app/services/flags.py)."""
    ref = flagmod.reference_date(db); cache: dict = {}
    for p in products:
        if p.flags is None:
            p.flags = FlagOut(**asdict(flagmod.flags_for(db, p.id, p.product_group_id, p.latest_price, ref, cache, p.match_level)))
