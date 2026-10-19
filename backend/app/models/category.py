from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.product import Product


class Category(TimestampMixin, Base):
    """A node in the category tree. Root categories have parent_id = NULL.

    Example: "Laptops & PCs" (root) -> "Laptops" -> "Gaming laptops".
    Products can live at any level; listing a category includes all its descendants.
    """

    __tablename__ = "categories"
    __table_args__ = (CheckConstraint("parent_id <> id", name="not_own_parent"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # RESTRICT: a category with subcategories can't be deleted by accident
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), unique=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Icon key understood by the storefront (see frontend/icons.js), e.g. "laptop"
    icon: Mapped[str | None] = mapped_column(String(40))
    # Order within the same parent in menus; lower comes first
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    products: Mapped[list["Product"]] = relationship(back_populates="category", lazy="raise")
