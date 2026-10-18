from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import OrderStatus

Text120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]
# Ukrainian mobile number in international format: +380XXXXXXXXX
Phone = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\+380\d{9}$")]


class CheckoutRequest(BaseModel):
    contact_name: Text120
    phone: Phone
    shipping_address: Address


class StatusChange(BaseModel):
    status: OrderStatus


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int | None
    product_name: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    status: OrderStatus
    total: Decimal
    contact_name: str
    phone: str
    shipping_address: str
    items: list[OrderItemOut]
    created_at: datetime
    updated_at: datetime
    cancelled_at: datetime | None
    cancel_reason: str | None
