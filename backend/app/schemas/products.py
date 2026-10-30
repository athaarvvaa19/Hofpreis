"""API response models."""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class PriceOut(BaseModel):
    price: float
    unit_price: float | None
    unit_price_unit: str | None
    is_promotion: bool
    observation_date: date | None
    price_scope: str
    region: str | None
    source: str
    source_detail: str | None
    verification_status: str


class ProductOut(BaseModel):
    id: int
    name: str
    brand: str | None
    ean: str | None
    chain: str
    category: str | None
    package: str | None        # human-readable size, e.g. "500 g"
    image_url: str | None
    latest_price: PriceOut | None
    score: float | None = None  # search relevance


class SearchResponse(BaseModel):
    query: str
    expanded_terms: list[str]
    total: int
    results: list[ProductOut]


class ChainSummary(BaseModel):
    chain: str
    cheapest: ProductOut | None
    cheapest_unit_price: float | None
    unit: str | None
    matches: int


class CompareResponse(BaseModel):
    query: str
    note: str
    chains: list[ChainSummary]


class ChainOut(BaseModel):
    id: int
    name: str
    chain_type: str
    products: int


class SourceOut(BaseModel):
    name: str
    source_type: str
    url: str | None
    licence: str | None
    coverage_note: str | None
    last_successful_import: str | None
    price_count: int
