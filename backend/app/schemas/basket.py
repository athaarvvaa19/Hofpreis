"""Basket request / response models."""
from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from app.schemas.products import ProductOut


class BasketLineIn(BaseModel):
    query: str | None = Field(None, max_length=100)
    product_group_id: int | None = None
    product_id: int | None = None
    quantity: int = Field(1, ge=1, le=99)          # number of packs of the chosen listing

    @model_validator(mode="after")
    def one_target(self):
        if sum(x is not None and x != "" for x in (self.query, self.product_group_id, self.product_id)) != 1:
            raise ValueError("give exactly one of query, product_group_id, product_id")
        return self


class BasketIn(BaseModel):
    lines: list[BasketLineIn] = Field(..., max_length=40)


class LineInfo(BaseModel):
    index: int
    label: str
    quantity: int
    resolved: str                    # "group" / "search" / "product" / "not_found"
    group_name: str | None = None
    warnings: list[str] = []


class ChainLine(BaseModel):
    line_index: int
    status: str                      # ranked / size_unknown / not_comparable (known size, other unit) / missing
    product: ProductOut | None = None
    pack: str | None = None
    quantity: int
    unit_price: float | None = None
    line_total: float | None = None  # shelf price of the pack x quantity; None when missing


class ChainBasket(BaseModel):
    chain: str
    complete: bool                   # every line has a listing with a known size, comparable by unit
    total: float | None              # only when complete
    partial_total: float | None      # sum of the lines that have a price (NOT comparable with other chains)
    rank: int | None                 # only complete chains are ranked
    lines: list[ChainLine]
    missing: list[str]
    size_unknown: list[str]
    not_comparable: list[str] = []
    price_dates: list[str] = []      # oldest and newest price date used (prices from different dates are not like-for-like)


class BasketResponse(BaseModel):
    lines: list[LineInfo]
    chains: list[ChainBasket]
    cheapest_chain: str | None
    note: str
