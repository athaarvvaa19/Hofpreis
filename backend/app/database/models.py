"""Relational schema for HofPreis.

Design rules taken from the project spec:
* every price is a separate dated observation (history is never overwritten);
* every price points to a data source and records its geographic scope;
* promotional prices are flagged and carry validity dates where known;
* products are stored per chain as listed; cross-chain matching is stored
  separately (product_groups) so a wrong match never alters the raw data.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (Boolean, Date, DateTime, Enum, Float, ForeignKey, Index,
                        Integer, String, Text, UniqueConstraint, func)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


PRICE_SCOPES = ("store", "city", "region", "national", "unknown")
SOURCE_TYPES = ("dataset", "official_feed", "brochure", "manual", "user_submitted")
VERIFICATION = ("unverified", "verified", "rejected")


class Chain(Base):
    """A supermarket chain, e.g. Lidl. Adding a chain is one row, no code change."""
    __tablename__ = "chains"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    chain_type: Mapped[str] = mapped_column(String(30), default="supermarket")  # supermarket/discounter/drugstore
    website_url: Mapped[str | None] = mapped_column(String(255))
    logo_url: Mapped[str | None] = mapped_column(String(255))
    stores: Mapped[list[Store]] = relationship(back_populates="chain")


class Store(Base):
    """A physical branch. Prices without a known branch leave store_id empty."""
    __tablename__ = "stores"
    id: Mapped[int] = mapped_column(primary_key=True)
    chain_id: Mapped[int] = mapped_column(ForeignKey("chains.id"))
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(80))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    chain: Mapped[Chain] = relationship(back_populates="stores")


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))


class ProductGroup(Base):
    """A set of chain listings judged to be the same or comparable product.

    Filled by the product-matching module (Sprint 2-3). match_level follows the
    spec: exact / same_variant_other_size / similar_other_brand (+ same_product_size_unknown, added in Sprint 3).
    """
    __tablename__ = "product_groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    name_en: Mapped[str | None] = mapped_column(String(200))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))


class Product(Base):
    """A product as one chain lists it."""
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    chain_id: Mapped[int] = mapped_column(ForeignKey("chains.id"), index=True)
    name: Mapped[str] = mapped_column(String(400))
    name_normalized: Mapped[str] = mapped_column(String(400))
    brand: Mapped[str | None] = mapped_column(String(120))
    ean: Mapped[str | None] = mapped_column(String(20), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), index=True)
    package_quantity: Mapped[float | None] = mapped_column(Float)   # in base units
    package_unit: Mapped[str | None] = mapped_column(String(10))    # g / ml / piece
    package_approximate: Mapped[bool] = mapped_column(Boolean, default=False)
    package_label: Mapped[str | None] = mapped_column(String(120))  # as printed by the source
    # where the size came from: label (parsed from the listing) / ean_match (same EAN at another
    # listing) / open_food_facts (lookup by EAN, ODbL, © Open Food Facts contributors)
    size_source: Mapped[str | None] = mapped_column(String(20))
    image_url: Mapped[str | None] = mapped_column(String(400))
    product_group_id: Mapped[int | None] = mapped_column(ForeignKey("product_groups.id"), index=True)
    match_level: Mapped[str | None] = mapped_column(String(40))
    match_confidence: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    chain: Mapped[Chain] = relationship()
    category: Mapped[Category | None] = relationship()
    prices: Mapped[list[PriceObservation]] = relationship(back_populates="product")

    __table_args__ = (UniqueConstraint("chain_id", "name_normalized", "ean", name="uq_product_listing",
                                       postgresql_nulls_not_distinct=True),)


class ProductMatch(Base):
    """A predicted link between two listings of different chains (written only by build_groups; rebuilt on every run).

    level: exact / same_product_size_unknown / same_variant_other_size / similar_other_brand.
    source: "ean" (same valid EAN, confidence 1.0) or "model" (classifier score). A prediction, never a fact.
    """
    __tablename__ = "product_matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_a_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    product_b_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("product_groups.id"), index=True)
    level: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(10))
    model_version: Mapped[str | None] = mapped_column(String(60))

    __table_args__ = (UniqueConstraint("product_a_id", "product_b_id", name="uq_product_match"),)


class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    source_type: Mapped[str] = mapped_column(Enum(*SOURCE_TYPES, name="source_type"))
    url: Mapped[str | None] = mapped_column(String(400))
    licence: Mapped[str | None] = mapped_column(String(200))
    coverage_note: Mapped[str | None] = mapped_column(Text)  # where/what the source actually covers
    last_successful_import: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(30), default="active")


class PriceObservation(Base):
    """One price seen at one time. Never updated in place."""
    __tablename__ = "price_observations"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    chain_id: Mapped[int] = mapped_column(ForeignKey("chains.id"), index=True)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"))
    price: Mapped[float] = mapped_column(Float)
    reference_price: Mapped[float | None] = mapped_column(Float)   # pre-discount price, if verified
    unit_price: Mapped[float | None] = mapped_column(Float)
    unit_price_unit: Mapped[str | None] = mapped_column(String(10))  # kg / l / piece
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    is_promotion: Mapped[bool] = mapped_column(Boolean, default=False)
    observation_date: Mapped[date | None] = mapped_column(Date, index=True)  # when the price applied
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    price_scope: Mapped[str] = mapped_column(Enum(*PRICE_SCOPES, name="price_scope"), default="unknown")
    region: Mapped[str | None] = mapped_column(String(120))  # e.g. "Bavaria (one REWE market)"
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"))
    source_detail: Mapped[str | None] = mapped_column(String(120))  # sub-source, e.g. open-prices
    verification_status: Mapped[str] = mapped_column(Enum(*VERIFICATION, name="verification"), default="unverified")
    collected_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    product: Mapped[Product] = relationship(back_populates="prices")
    chain: Mapped[Chain] = relationship()
    source: Mapped[DataSource] = relationship()

    __table_args__ = (
        Index("ix_price_product_date", "product_id", "observation_date"),
        UniqueConstraint("product_id", "observation_date", "price", "source_id", "source_detail",
                         name="uq_price_observation", postgresql_nulls_not_distinct=True),
    )
