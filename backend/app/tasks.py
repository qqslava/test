"""Background tasks.

Celery workers are synchronous; our data layer is async. Each task therefore runs its
coroutine with asyncio.run(), and the worker uses non-pooled DB connections
(DB_NULL_POOL=true) because every asyncio.run() starts a fresh event loop.
"""

import asyncio
import logging
import smtplib
from datetime import timedelta

from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.db import SessionLocal
from app.email import send_email
from app.models import OrderStatus, User
from app.services.orders import cancel_expired, load_order
from app.worker import celery_app

log = logging.getLogger(__name__)

SUBJECTS = {
    OrderStatus.PENDING: "Order #{id} received",
    OrderStatus.PAID: "Order #{id} is paid",
    OrderStatus.SHIPPED: "Order #{id} has shipped",
    OrderStatus.COMPLETED: "Order #{id} completed",
    OrderStatus.CANCELLED: "Order #{id} cancelled",
}


async def _order_email(order_id: int, status: OrderStatus) -> tuple[str, str, str] | None:
    async with SessionLocal() as session:
        order = await load_order(session, order_id)
        if order is None:
            return None
        user = await session.get(User, order.user_id)

    lines = [
        f"Hi {order.contact_name},",
        "",
        f"Your order #{order.id} is now: {status}.",
    ]
    if status == OrderStatus.CANCELLED and order.cancel_reason:
        lines.append(f"Reason: {order.cancel_reason}")
    lines += ["", "Items:"]
    lines += [f"  - {i.product_name} x{i.quantity}: {i.line_total} UAH" for i in order.items]
    lines += ["", f"Total: {order.total} UAH"]
    if status == OrderStatus.PENDING:
        ttl = get_settings().order_payment_ttl_minutes
        lines += ["", f"Please pay within {ttl} minutes, otherwise the order is cancelled."]
    return user.email, SUBJECTS[status].format(id=order.id), "\n".join(lines)


@celery_app.task(
    autoretry_for=(OSError, smtplib.SMTPException),
    retry_backoff=True,  # 1s, 2s, 4s, ... between attempts
    max_retries=5,
)
def send_order_email(order_id: int, status: str) -> None:
    """Notify the customer that the order reached `status`.

    The status is passed in, not read from the DB: by the time a queued task runs, the
    order may have moved on (e.g. already paid), and the customer must still get the
    "received" email for the event that actually happened.
    """
    email = asyncio.run(_order_email(order_id, OrderStatus(status)))
    if email is None:
        log.warning("Order %s not found, email skipped", order_id)
        return
    send_email(*email)


@celery_app.task
def cancel_expired_orders() -> list[int]:
    """Periodic: release stock held by orders that were never paid."""

    async def _run() -> list[int]:
        ttl = timedelta(minutes=get_settings().order_payment_ttl_minutes)
        async with SessionLocal() as session:
            return await cancel_expired(session, ttl)

    cancelled = asyncio.run(_run())
    for order_id in cancelled:
        send_order_email.delay(order_id, OrderStatus.CANCELLED)
    if cancelled:
        log.info("Cancelled expired orders: %s", cancelled)
    return cancelled


async def enqueue_order_email(order_id: int, status: OrderStatus) -> None:
    """Called from API handlers. Publishing to the broker is blocking I/O, so it runs in a
    thread. A broker outage must not fail the request: the order is already committed."""
    try:
        await run_in_threadpool(send_order_email.delay, order_id, status)
    except Exception:  # noqa: BLE001
        log.exception("Could not enqueue email for order %s", order_id)
