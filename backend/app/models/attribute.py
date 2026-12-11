from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Attribute(TimestampMixin, Base):
    """A product characteristic, e.g. RAM, screen size, CPU.

    Values live on the product itself (Product.specs, a JSONB dict keyed by `code`),
    so adding a new characteristic is just a new row here — no schema migration.
    `filterable` attributes show up as filters (facets) in the catalog.
    """

    __tablename__ = "attributes"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Key in Product.specs: lowercase latin + underscores, e.g. "ram_gb"
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    unit: Mapped[str | None] = mapped_column(String(20))  # e.g. "GB", '"'
    filterable: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Display order on product pages and in the filter sidebar
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
