from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.models.base import Base, TimestampMixin
from app.models.brand import Brand
from app.models.category import Category


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint("stock >= 0", name="stock_non_negative"),
        # A "was" price only makes sense if it's higher than the current one
        CheckConstraint("old_price IS NULL OR old_price > price", name="old_price_above_price"),
        CheckConstraint("rating_avg BETWEEN 0 AND 5", name="rating_avg_range"),
        # GIN index makes spec filters like specs->>'ram_gb' = '16' fast
        Index("ix_products_specs", "specs", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # RESTRICT: a category with products can't be deleted by accident
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    brand_id: Mapped[int | None] = mapped_column(
        ForeignKey("brands.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Money is never float
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # Crossed-out price shown next to a discounted one
    old_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    stock: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Characteristics keyed by Attribute.code: {"ram_gb": 16, "cpu": "Core i5-1335U"}
    specs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")

    # Denormalized from reviews, kept in sync in the same transaction (see api/reviews.py),
    # so the catalog can sort by rating without aggregating reviews on every request
    rating_avg: Mapped[Decimal] = mapped_column(Numeric(3, 2), default=0, server_default="0")
    rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    category: Mapped[Category] = relationship(back_populates="products", lazy="raise")
    brand: Mapped[Brand | None] = relationship(lazy="raise")

    @property
    def discount_percent(self) -> int | None:
        if not self.old_price:
            return None
        return round((1 - self.price / self.old_price) * 100)

    images: Mapped[list["ProductImage"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="ProductImage.position",
        lazy="raise",
    )


class ProductImage(Base):
    __tablename__ = "product_images"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(255), unique=True)  # object key in the bucket
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    product: Mapped[Product] = relationship(back_populates="images", lazy="raise")

    @property
    def url(self) -> str:
        s = get_settings()
        return f"{s.s3_public_url.rstrip('/')}/{s.s3_bucket}/{self.key}"
