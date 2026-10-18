from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.common import PatchModel, Slug

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Price = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Stock = Annotated[int, Field(ge=0)]


# --- Categories ---


class CategoryCreate(BaseModel):
    name: Name
    slug: Slug


class CategoryUpdate(PatchModel):
    name: Name | None = None
    slug: Slug | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str


# --- Products ---


class ProductCreate(BaseModel):
    category_id: int
    name: Name
    slug: Slug
    description: str = Field(default="", max_length=10_000)
    price: Price
    stock: Stock = 0
    is_active: bool = True


class ProductUpdate(PatchModel):
    category_id: int | None = None
    name: Name | None = None
    slug: Slug | None = None
    description: str | None = Field(default=None, max_length=10_000)
    price: Price | None = None
    stock: Stock | None = None
    is_active: bool | None = None


class ProductImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    position: int


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str
    price: Decimal
    stock: int
    is_active: bool
    category: CategoryOut
    images: list[ProductImageOut]
    created_at: datetime
    updated_at: datetime
