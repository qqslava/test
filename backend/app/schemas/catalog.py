from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.common import PatchModel, Slug

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Price = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
Stock = Annotated[int, Field(ge=0)]
# Icon keys are plain identifiers; the storefront maps them to SVGs
IconKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,39}$")]
# Attribute codes are JSON keys inside Product.specs
AttributeCode = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
SpecValue = str | int | float | bool
Specs = dict[AttributeCode, SpecValue]


# --- Categories ---


class CategoryCreate(BaseModel):
    name: Name
    slug: Slug
    parent_id: int | None = None
    description: str = Field(default="", max_length=2000)
    icon: IconKey | None = None
    position: int = 0


class CategoryUpdate(PatchModel):
    nullable_fields = frozenset({"parent_id", "icon"})

    name: Name | None = None
    slug: Slug | None = None
    parent_id: int | None = None  # null = move to the top level
    description: str | None = Field(default=None, max_length=2000)
    icon: IconKey | None = None
    position: int | None = None


class CategoryRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str


class CategoryOut(CategoryRef):
    parent_id: int | None
    description: str
    icon: str | None
    position: int


class CategoryDetail(CategoryOut):
    breadcrumbs: list[CategoryRef]  # root first, the category itself excluded
    children: list[CategoryOut]


class CategoryNode(CategoryOut):
    product_count: int  # active products in this category and all its descendants
    children: list["CategoryNode"]


# --- Brands ---


class BrandCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    slug: Slug


class BrandUpdate(PatchModel):
    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None
    ) = None
    slug: Slug | None = None


class BrandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str


# --- Attributes ---


class AttributeCreate(BaseModel):
    code: AttributeCode
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    unit: str | None = Field(default=None, max_length=20)
    filterable: bool = True
    position: int = 0


class AttributeUpdate(PatchModel):
    nullable_fields = frozenset({"unit"})

    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None
    ) = None
    unit: str | None = Field(default=None, max_length=20)
    filterable: bool | None = None
    position: int | None = None


class AttributeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    unit: str | None
    filterable: bool
    position: int


# --- Products ---


class ProductCreate(BaseModel):
    category_id: int
    brand_id: int | None = None
    name: Name
    slug: Slug
    description: str = Field(default="", max_length=10_000)
    price: Price
    old_price: Price | None = None
    stock: Stock = 0
    is_active: bool = True
    specs: Specs = Field(default_factory=dict)

    @model_validator(mode="after")
    def _old_price_above_price(self):
        if self.old_price is not None and self.old_price <= self.price:
            raise ValueError("old_price must be greater than price")
        return self


class ProductUpdate(PatchModel):
    nullable_fields = frozenset({"brand_id", "old_price"})

    category_id: int | None = None
    brand_id: int | None = None
    name: Name | None = None
    slug: Slug | None = None
    description: str | None = Field(default=None, max_length=10_000)
    price: Price | None = None
    old_price: Price | None = None  # null = remove the discount
    stock: Stock | None = None
    is_active: bool | None = None
    # Replaces the whole dict; send the full set of characteristics
    specs: Specs | None = None


class ImageOrder(BaseModel):
    image_ids: list[int] = Field(min_length=1, max_length=50)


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
    old_price: Decimal | None
    discount_percent: int | None
    stock: int
    is_active: bool
    category: CategoryRef
    brand: BrandOut | None
    # Raw values keyed by attribute code; names and units come from GET /attributes
    specs: dict[str, SpecValue]
    rating_avg: Decimal
    rating_count: int
    images: list[ProductImageOut]
    created_at: datetime
    updated_at: datetime


# --- Facets (filter sidebar) ---


class FacetValue(BaseModel):
    value: str
    label: str
    count: int


class SpecFacet(BaseModel):
    code: str
    name: str
    unit: str | None
    values: list[FacetValue]


class PriceRange(BaseModel):
    min: Decimal | None
    max: Decimal | None


class Facets(BaseModel):
    total: int
    brands: list[FacetValue]
    specs: list[SpecFacet]
    price: PriceRange
    on_sale: int  # how many matching products are discounted


# --- Reviews ---


class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    text: str = Field(default="", max_length=2000)


class ReviewOut(BaseModel):
    id: int
    rating: int
    text: str
    author: str
    is_mine: bool
    created_at: datetime
    updated_at: datetime
