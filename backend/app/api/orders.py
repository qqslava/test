from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, CurrentUser, RedisDep, SessionDep
from app.models import Order, OrderStatus
from app.schemas.common import Page
from app.schemas.order import CheckoutRequest, OrderOut, StatusChange
from app.services import orders as order_service
from app.services.cart import Cart
from app.tasks import enqueue_order_email

router = APIRouter(prefix="/orders", tags=["orders"])


def _raise(exc: order_service.OrderError):
    raise HTTPException(exc.status_code, exc.detail) from None


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def place_order(
    body: CheckoutRequest, user: CurrentUser, session: SessionDep, redis: RedisDep
) -> Order:
    """Turn the current cart into an order. Stock is reserved until payment or expiry."""
    cart = Cart(redis, user.id)
    try:
        order = await order_service.checkout(session, user, await cart.items(), **body.model_dump())
    except order_service.OrderError as exc:
        _raise(exc)
    await cart.clear()
    await enqueue_order_email(order.id, OrderStatus.PENDING)
    return order


@router.get("", response_model=Page[OrderOut])
async def list_orders(
    user: CurrentUser,
    session: SessionDep,
    status_filter: Annotated[OrderStatus | None, Query(alias="status")] = None,
    all_users: Annotated[bool, Query(description="Admins only: orders of every user")] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    if all_users and not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only")

    filters = [] if all_users else [Order.user_id == user.id]
    if status_filter:
        filters.append(Order.status == status_filter)

    total = await session.scalar(select(func.count()).select_from(Order).where(*filters))
    items = await session.scalars(
        select(Order)
        .where(*filters)
        .options(selectinload(Order.items))
        .order_by(Order.created_at.desc(), Order.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return {"items": list(items), "total": total or 0, "limit": limit, "offset": offset}


async def _get_visible(session: SessionDep, user: CurrentUser, order_id: int) -> Order:
    order = await order_service.load_order(session, order_id)
    # Someone else's order is reported as missing, not forbidden: don't leak that it exists
    if order is None or (order.user_id != user.id and not user.is_admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return order


@router.get("/{order_id}", response_model=OrderOut)
async def get_order(order_id: int, user: CurrentUser, session: SessionDep) -> Order:
    return await _get_visible(session, user, order_id)


@router.post("/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(order_id: int, user: CurrentUser, session: SessionDep) -> Order:
    """Customers can cancel their own orders while they're still unpaid."""
    await _get_visible(session, user, order_id)
    try:
        order, _ = await order_service.change_status(
            session,
            order_id,
            OrderStatus.CANCELLED,
            reason="Cancelled by customer",
            allowed_from={OrderStatus.PENDING},
        )
    except order_service.OrderError as exc:
        _raise(exc)
    await enqueue_order_email(order.id, OrderStatus.CANCELLED)
    return order


@router.patch("/{order_id}/status", response_model=OrderOut)
async def set_status(order_id: int, body: StatusChange, session: SessionDep, _: AdminUser) -> Order:
    """Admin: move an order through the state machine (pending → paid → shipped → completed)."""
    try:
        order, _previous = await order_service.change_status(
            session, order_id, body.status, reason="Cancelled by shop"
        )
    except order_service.OrderError as exc:
        _raise(exc)
    await enqueue_order_email(order.id, body.status)
    return order
