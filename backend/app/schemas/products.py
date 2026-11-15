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


class FlagOut(BaseModel):
    version: str
    badges: list[str]               # possible_deal / unusually_high / suspect_price / historical
    status: str                     # ok / no_group / weak_match_level / no_unit_price / not_enough_listings / promotion
    z: float | None
    robust_z: float | None          # used for the badges
    percentile: float | None
    baseline_n: int
    baseline_median: float | None
    unit: str | None
    price_date: date | None
    current: bool
    caveat: str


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
    flags: FlagOut | None = None           # deal / anomaly flags (set on detail, compare and matches responses)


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
