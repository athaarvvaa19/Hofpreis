"""Cross-chain comparison, chains, data sources and dataset statistics."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models import Chain, DataSource, PriceObservation, Product
from app.schemas.basket import BasketIn, BasketResponse
from app.schemas.products import ChainOut, CompareResponse, SourceOut
from app.services.basket import basket_compare
from app.services.product_service import NOTE_GROUP, attach_flags, compare_by_chain, compare_by_group, group_info

router = APIRouter(prefix="/api", tags=["prices"])

COMPARE_NOTE = ("Cheapest matching listing per chain from the imported datasets. Prices come from "
                "different regions and dates (see each price's region and date); they are not Hof shelf prices.")


@router.get("/prices/compare", response_model=CompareResponse)
def compare(q: str = Query(..., min_length=1, max_length=100), db: Session = Depends(get_db)):
    grouped = compare_by_group(db, q)
    if grouped:
        chains, group, anchor_id, similar = grouped
        attach_flags(db, [c.cheapest for c in chains if c.cheapest] + similar)
        return CompareResponse(query=q, note=COMPARE_NOTE + " " + NOTE_GROUP, chains=chains, mode="group",
                               group=group_info(db, group.id), anchor_product_id=anchor_id, similar=similar,
                               size_unknown_count=sum(len(c.size_unknown) for c in chains))
    chains = compare_by_chain(db, q)
    attach_flags(db, [c.cheapest for c in chains if c.cheapest])
    return CompareResponse(query=q, note=COMPARE_NOTE, chains=chains, mode="search",
                           size_unknown_count=sum(len(c.size_unknown) for c in chains))


@router.get("/supermarkets", response_model=list[ChainOut])
def chains(db: Session = Depends(get_db)):
    rows = db.execute(select(Chain, func.count(Product.id)).outerjoin(Product, Product.chain_id == Chain.id)
                      .group_by(Chain.id).order_by(func.count(Product.id).desc())).all()
    return [ChainOut(id=c.id, name=c.name, chain_type=c.chain_type, products=n) for c, n in rows]


@router.get("/sources", response_model=list[SourceOut])
def sources(db: Session = Depends(get_db)):
    rows = db.execute(select(DataSource, func.count(PriceObservation.id))
                      .outerjoin(PriceObservation, PriceObservation.source_id == DataSource.id)
                      .group_by(DataSource.id)).all()
    return [SourceOut(name=s.name, source_type=s.source_type, url=s.url, licence=s.licence,
                      coverage_note=s.coverage_note,
                      last_successful_import=s.last_successful_import.isoformat() if s.last_successful_import else None,
                      price_count=n) for s, n in rows]


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    return {
        "products": db.scalar(select(func.count(Product.id))),
        "price_observations": db.scalar(select(func.count(PriceObservation.id))),
        "chains": db.scalar(select(func.count(Chain.id))),
        "promotions": db.scalar(select(func.count(PriceObservation.id)).where(PriceObservation.is_promotion)),
        "oldest_observation": db.scalar(select(func.min(PriceObservation.observation_date))),
        "newest_observation": db.scalar(select(func.max(PriceObservation.observation_date))),
    }


@router.post("/basket/compare", response_model=BasketResponse)
def basket(body: BasketIn, db: Session = Depends(get_db)):
    if not body.lines:
        raise HTTPException(400, "The basket is empty")
    return basket_compare(db, body)
