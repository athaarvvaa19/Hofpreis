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
    package_known: bool = False  # False = "size unknown": shown, never ranked by unit price, never estimated
    product_group_id: int | None = None
    match_level: str | None = None        # exact / same_product_size_unknown / same_variant_other_size / similar_other_brand
    match_confidence: float | None = None  # model prediction (1.0 only for a shared valid EAN)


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
    size_unknown: list[ProductOut] = []   # listings without a known size: shown, not ranked


class GroupInfo(BaseModel):
    id: int
    name: str
    name_en: str | None
    members: int


class CompareResponse(BaseModel):
    query: str
    note: str
    chains: list[ChainSummary]
    mode: str = "search"                  # "group" = compared inside a predicted product group, "search" = text search fallback
    group: GroupInfo | None = None
    anchor_product_id: int | None = None
    size_unknown_count: int = 0
    similar: list[ProductOut] = []        # weaker "similar product" links: shown, never ranked


class MatchOut(BaseModel):
    product: ProductOut
    level: str
    confidence: float
    source: str                           # "ean" or "model"


class MatchesResponse(BaseModel):
    product: ProductOut
    group: GroupInfo | None
    note: str
    matches: list[MatchOut]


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
