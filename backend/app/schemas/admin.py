"""Response and request models of the admin panel API (/admin/*)."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models import Role
from app.schemas.common import PatchModel
from app.schemas.order import OrderOut

# --- Dashboard ---


class ProductStats(BaseModel):
    total: int
    active: int
    hidden: int
    out_of_stock: int  # active products with stock 0
    low_stock: int  # active products with 0 < stock <= threshold


class DayRevenue(BaseModel):
    day: date
    orders: int
    revenue: Decimal


class OrderStats(BaseModel):
    by_status: dict[str, int]
    today: int
    revenue_30d: Decimal  # paid + shipped + completed
    by_day: list[DayRevenue]  # last 14 days, oldest first, zeros included


class CustomerStats(BaseModel):
    total: int
    new_7d: int


class ReviewStats(BaseModel):
    total: int
    new_7d: int


class LowStockItem(BaseModel):
    id: int
    name: str
    slug: str
    stock: int


class AdminOrderOut(OrderOut):
    customer_email: str


class Stats(BaseModel):
    products: ProductStats
    orders: OrderStats
    customers: CustomerStats
    reviews: ReviewStats
    low_stock_items: list[LowStockItem]
    recent_orders: list[AdminOrderOut]


# --- Users ---


class AdminUserOut(BaseModel):
    id: int
    email: str
    full_name: str | None
    role: Role
    is_active: bool
    created_at: datetime
    orders_count: int


class AdminUserUpdate(PatchModel):
    role: Role | None = None
    is_active: bool | None = None


# --- Reviews ---


class ReviewProduct(BaseModel):
    id: int
    name: str
    slug: str


class ReviewAuthor(BaseModel):
    id: int
    email: str
    full_name: str | None


class AdminReviewOut(BaseModel):
    id: int
    rating: int
    text: str
    created_at: datetime
    product: ReviewProduct
    user: ReviewAuthor


# --- CSV import ---


class ImportRowError(BaseModel):
    row: int  # line number in the file, header is line 1
    slug: str | None
    message: str


class ImportReport(BaseModel):
    dry_run: bool
    applied: bool  # false when it was a dry run or when any row had errors
    rows: int
    created: int
    updated: int
    errors: list[ImportRowError]
