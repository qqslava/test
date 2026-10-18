from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class CartItemSet(BaseModel):
    quantity: int = Field(ge=1)


class CartProduct(BaseModel):
    id: int
    name: str
    slug: str
    price: Decimal
    stock: int
    image_url: str | None


class CartLine(BaseModel):
    product: CartProduct | None  # None if the product was deleted meanwhile
    product_id: int
    quantity: int
    line_total: Decimal
    # Why this line can't be checked out as is; None = all good
    issue: Literal["unavailable", "insufficient_stock"] | None = None


class CartOut(BaseModel):
    items: list[CartLine]
    total: Decimal
    items_count: int
    can_checkout: bool
