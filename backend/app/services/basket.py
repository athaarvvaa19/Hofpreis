"""Basket totals per chain.

For every basket line the candidate listings come from the predicted product group (or, without a group, from the
text search). Per chain the cheapest listing by unit price within the line's dominant unit (kg / l / piece) is used, and
the line total is the SHELF price of that pack x quantity. Rules:
  * a missing price is never estimated: the chain is "incomplete" and lists what is missing;
  * a listing without a known size is shown but is not a comparable pick: the chain is incomplete for that line;
  * only chains that cover all lines are ranked;
  * a warning is added when the chosen packs of one line differ a lot in size across chains (totals then compare
    packs, not equal amounts).
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.models import Product, ProductGroup
from app.schemas.basket import BasketIn, BasketResponse, ChainBasket, ChainLine, LineInfo
from app.schemas.products import ChainSummary, ProductOut
from app.services.product_service import (_latest_prices, _products_out, attach_flags, chains_for_group, compare_by_chain,
                                          compare_by_group, product_out)

PACK_RATIO_WARN = 2.0
NOTE = ("Totals use the cheapest listing per chain for each line (price per kg / l / piece within one unit), multiplied by the "
        "quantity of packs. Only chains that cover every line are ranked; nothing is estimated. Prices come from different "
        "dates and regions (not Hof). Matches are model predictions, not facts.")


def resolve_line(db: Session, line) -> tuple[str, str, str | None, list[ChainSummary]]:
    """-> (label, resolved kind, group name, per-chain summaries)"""
    if line.product_id is not None:
        prod = db.scalar(select(Product).options(joinedload(Product.chain)).where(Product.id == line.product_id))
        if prod is None:
            return f"product {line.product_id}", "not_found", None, []
        if prod.product_group_id:
            summaries, _ = chains_for_group(db, prod.product_group_id, prod.id)
            g = db.get(ProductGroup, prod.product_group_id)
            return prod.name, "group", g.name if g else None, summaries
        out = product_out(prod, _latest_prices(db, [prod.id]).get(prod.id))
        if out.latest_price is None:
            return prod.name, "not_found", None, []
        ranked = out.package_known and out.latest_price.unit_price is not None
        return prod.name, "product", None, [ChainSummary(chain=out.chain, cheapest=out, cheapest_unit_price=out.latest_price.unit_price if ranked else None,
                                                         unit=out.latest_price.unit_price_unit if ranked else None, matches=1,
                                                         size_unknown=[] if ranked else [out])]
    if line.product_group_id is not None:
        g = db.get(ProductGroup, line.product_group_id)
        if g is None:
            return f"group {line.product_group_id}", "not_found", None, []
        summaries, _ = chains_for_group(db, g.id)
        return g.name, "group", g.name, summaries
    grouped = compare_by_group(db, line.query)
    if grouped:
        summaries, g, _, _ = grouped
        return line.query, "group", g.name, summaries
    summaries = compare_by_chain(db, line.query)
    return line.query, ("search" if summaries else "not_found"), None, summaries


def basket_compare(db: Session, basket: BasketIn) -> BasketResponse:
    infos: list[LineInfo] = []
    per_line: list[dict[str, ChainSummary]] = []
    for k, line in enumerate(basket.lines):
        label, kind, gname, summaries = resolve_line(db, line)
        attach_flags(db, [s.cheapest for s in summaries if s.cheapest])
        infos.append(LineInfo(index=k, label=label, quantity=line.quantity, resolved=kind, group_name=gname))
        per_line.append({s.chain: s for s in summaries})
    # pack-size warning per line (ranked picks only, same unit)
    for k, by_chain in enumerate(per_line):
        packs = [(c, s.cheapest.latest_price) for c, s in by_chain.items() if s.cheapest_unit_price is not None]
        sizes = []
        for c, s in by_chain.items():
            if s.cheapest_unit_price is not None and s.cheapest.package:
                sizes.append((c, s.cheapest.package))
        qty = []
        for c, s in by_chain.items():
            if s.cheapest_unit_price is not None:
                p = s.cheapest
                if p.latest_price.unit_price and p.latest_price.unit_price > 0:
                    qty.append((c, p.latest_price.price / p.latest_price.unit_price))   # pack size in kg / l / pieces
        if len(qty) >= 2 and max(q for _, q in qty) / min(q for _, q in qty) > PACK_RATIO_WARN:
            infos[k].warnings.append("Pack sizes differ a lot between chains (" + ", ".join(f"{c}: {p}" for c, p in sizes) +
                                     "): line totals compare packs, not equal amounts.")
        if infos[k].resolved == "not_found":
            infos[k].warnings.append("Nothing found for this line: no chain can be complete.")
    chains = sorted({c for by in per_line for c in by})
    out: list[ChainBasket] = []
    for chain in chains:
        lines, missing, unknown, other = [], [], [], []
        dates = []
        total = part = 0.0
        for k, by in enumerate(per_line):
            q = basket.lines[k].quantity; s = by.get(chain)
            if s is None or s.cheapest is None or s.cheapest.latest_price is None:
                lines.append(ChainLine(line_index=k, status="missing", quantity=q)); missing.append(infos[k].label); continue
            p: ProductOut = s.cheapest
            lt = round(p.latest_price.price * q, 2)
            if p.latest_price.observation_date:
                dates.append(p.latest_price.observation_date)
            if s.cheapest_unit_price is None and p.package_known:   # known size but another unit (e.g. l vs kg): not comparable
                lines.append(ChainLine(line_index=k, status="not_comparable", product=p, pack=p.package, quantity=q, line_total=lt))
                other.append(infos[k].label); part += lt
            elif s.cheapest_unit_price is None:       # size unknown: shown, not a comparable pick, never estimated
                lines.append(ChainLine(line_index=k, status="size_unknown", product=p, pack=None, quantity=q, line_total=lt))
                unknown.append(infos[k].label); part += lt
            else:
                lines.append(ChainLine(line_index=k, status="ranked", product=p, pack=p.package, quantity=q,
                                       unit_price=s.cheapest_unit_price, line_total=lt)); total += lt; part += lt
        complete = not missing and not unknown and not other and len(lines) > 0
        out.append(ChainBasket(chain=chain, complete=complete, total=round(total, 2) if complete else None,
                               partial_total=None if complete or part == 0 else round(part, 2), rank=None,
                               lines=lines, missing=missing, size_unknown=unknown, not_comparable=other,
                               price_dates=[str(min(dates)), str(max(dates))] if dates else []))
    done = sorted((c for c in out if c.complete), key=lambda c: c.total)
    for r, c in enumerate(done, start=1):
        c.rank = r
    out.sort(key=lambda c: (c.rank is None, c.rank or 0, -(len(c.lines) - len(c.missing)), c.chain))
    return BasketResponse(lines=infos, chains=out, cheapest_chain=done[0].chain if done else None, note=NOTE)
