"""Product search, details and price history endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.connection import get_db
from app.database.models import Product
from app.schemas.products import MatchesResponse, PriceOut, ProductOut, SearchResponse
from app.services.product_service import (NOTE_GROUP, _latest_prices, group_info, product_history, product_matches,
                                          product_out, search_products, attach_flags)

router = APIRouter(prefix="/api/products", tags=["products"])


@router.get("/search", response_model=SearchResponse)
def search(q: str = Query(..., min_length=1, max_length=100), chain: str | None = None,
           limit: int = Query(40, ge=1, le=200), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    terms, total, results = search_products(db, q, chain, limit, offset)
    return SearchResponse(query=q, expanded_terms=terms, total=total, results=results)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int, db: Session = Depends(get_db)):
    prod = db.scalar(select(Product).options(joinedload(Product.chain), joinedload(Product.category))
                     .where(Product.id == product_id))
    if prod is None:
        raise HTTPException(404, "Product not found")
    out = product_out(prod, _latest_prices(db, [product_id]).get(product_id))
    attach_flags(db, [out])
    return out


@router.get("/{product_id}/history", response_model=list[PriceOut])
def history(product_id: int, db: Session = Depends(get_db)):
    return product_history(db, product_id)


@router.get("/{product_id}/matches", response_model=MatchesResponse)
def matches(product_id: int, db: Session = Depends(get_db)):
    prod = db.scalar(select(Product).options(joinedload(Product.chain), joinedload(Product.category)).where(Product.id == product_id))
    if prod is None:
        raise HTTPException(404, "Product not found")
    found, _ = product_matches(db, product_id)
    me = product_out(prod, _latest_prices(db, [product_id]).get(product_id))
    attach_flags(db, [me] + [m.product for m in found])
    return MatchesResponse(product=me, group=group_info(db, prod.product_group_id), note=NOTE_GROUP, matches=found)
