"""Order business logic. Everything that touches stock lives here, in one place.

Concurrency rules (the reason this module exists):
- Checkout locks the product rows it needs with SELECT ... FOR UPDATE, always in
  ascending id order. Two buyers racing for the last item queue up on the row lock;
  the second one then sees stock = 0 and gets a clean 409 instead of overselling.
- Restocking uses `stock = stock + n` in SQL (never read-modify-write in Python),
  also in ascending product id order, so it can't deadlock with a checkout.
- Status changes lock the order row first, so a customer cancelling and the expiry
  job cancelling at the same moment can't both restock the same items.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import TRANSITIONS, Order, OrderItem, OrderStatus, Product, User


class OrderError(Exception):
    def __init__(self, status_code: int, detail):
        self.status_code = status_code
        self.detail = detail
        super().__init__(str(detail))


async def load_order(session: AsyncSession, order_id: int, *, lock: bool = False) -> Order | None:
    stmt = select(Order).where(Order.id == order_id).options(selectinload(Order.items))
    if lock:
        stmt = stmt.with_for_update(of=Order)
    return await session.scalar(stmt)


async def checkout(
    session: AsyncSession,
    user: User,
    cart_items: dict[int, int],
    *,
    contact_name: str,
    phone: str,
    shipping_address: str,
) -> Order:
    if not cart_items:
        raise OrderError(409, "Cart is empty")

    products = {
        p.id: p
        for p in await session.scalars(
            select(Product)
            .where(Product.id.in_(cart_items.keys()))
            .order_by(Product.id)  # consistent lock order = no deadlocks
            .with_for_update()
        )
    }

    problems = []
    for product_id, quantity in sorted(cart_items.items()):
        product = products.get(product_id)
        if product is None or not product.is_active:
            problems.append({"product_id": product_id, "issue": "unavailable"})
        elif product.stock < quantity:
            problems.append(
                {
                    "product_id": product_id,
                    "issue": "insufficient_stock",
                    "requested": quantity,
                    "available": product.stock,
                }
            )
    if problems:
        await session.rollback()  # release the row locks right away
        raise OrderError(409, {"message": "Some items can't be ordered", "problems": problems})

    order = Order(
        user_id=user.id,
        status=OrderStatus.PENDING,
        contact_name=contact_name,
        phone=phone,
        shipping_address=shipping_address,
        total=Decimal("0"),
    )
    for product_id, quantity in sorted(cart_items.items()):
        product = products[product_id]
        product.stock -= quantity  # safe: the row is locked until commit
        order.items.append(
            OrderItem(
                product_id=product.id,
                product_name=product.name,
                unit_price=product.price,
                quantity=quantity,
            )
        )
        order.total += product.price * quantity

    session.add(order)
    await session.commit()
    return await load_order(session, order.id)


async def _restock(session: AsyncSession, order: Order) -> None:
    for item in sorted(order.items, key=lambda i: i.product_id or 0):
        if item.product_id is None:  # product deleted since — nothing to return it to
            continue
        await session.execute(
            update(Product)
            .where(Product.id == item.product_id)
            .values(stock=Product.stock + item.quantity)
        )


async def change_status(
    session: AsyncSession,
    order_id: int,
    new_status: OrderStatus,
    *,
    reason: str | None = None,
    allowed_from: set[OrderStatus] | None = None,
) -> tuple[Order, OrderStatus]:
    """Move an order to a new status. Returns (order, previous_status).

    `allowed_from` narrows the state machine further, e.g. customers may only cancel
    orders that are still pending.
    """
    order = await load_order(session, order_id, lock=True)
    if order is None:
        raise OrderError(404, "Order not found")

    current = OrderStatus(order.status)
    if new_status not in TRANSITIONS[current] or (allowed_from and current not in allowed_from):
        await session.rollback()
        raise OrderError(409, f"Cannot change order status from {current} to {new_status}")

    if new_status == OrderStatus.CANCELLED:
        await _restock(session, order)
        order.cancelled_at = datetime.now(UTC)
        order.cancel_reason = reason
    order.status = new_status

    await session.commit()
    session.expire_all()
    return await load_order(session, order_id), current


async def cancel_expired(
    session: AsyncSession, ttl: timedelta, now: datetime | None = None
) -> list[int]:
    """Cancel pending orders older than `ttl` and return their stock. Returns cancelled ids."""
    cutoff = (now or datetime.now(UTC)) - ttl
    ids = list(
        await session.scalars(
            select(Order.id)
            .where(Order.status == OrderStatus.PENDING, Order.created_at < cutoff)
            .order_by(Order.id)
            .limit(100)
            # Orders someone is touching right now are skipped and retried next run
            .with_for_update(skip_locked=True)
        )
    )
    await session.rollback()

    cancelled = []
    for order_id in ids:
        try:
            await change_status(
                session,
                order_id,
                OrderStatus.CANCELLED,
                reason="Payment timeout",
                allowed_from={OrderStatus.PENDING},
            )
        except OrderError:
            continue  # paid or cancelled in the meantime — fine
        cancelled.append(order_id)
    return cancelled
