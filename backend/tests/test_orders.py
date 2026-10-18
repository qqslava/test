import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.db import engine
from app.email import OUTBOX
from app.tasks import cancel_expired_orders

SHIPPING = {
    "contact_name": "Jane Doe",
    "phone": "+380501234567",
    "shipping_address": "Uman, Nova Poshta branch 1",
}


async def add_to_cart(client, headers, product_id, quantity=1):
    resp = await client.put(
        f"/cart/items/{product_id}", json={"quantity": quantity}, headers=headers
    )
    assert resp.status_code == 200, resp.text


async def checkout(client, headers, **overrides):
    return await client.post("/orders", json=SHIPPING | overrides, headers=headers)


async def stock_of(client, slug) -> int:
    # Admin-independent read straight from the DB, so inactive products count too
    async with engine.connect() as conn:
        return (
            await conn.execute(text("SELECT stock FROM products WHERE slug = :s"), {"s": slug})
        ).scalar()


@pytest.fixture
async def order(client, customer_headers, make_product):
    """A pending order: 2 x ThinkPad (stock 5 -> 3)."""
    product = await make_product(stock=5)
    await add_to_cart(client, customer_headers, product["id"], 2)
    resp = await checkout(client, customer_headers)
    assert resp.status_code == 201, resp.text
    OUTBOX.clear()  # tests below care only about emails they trigger themselves
    return resp.json()


async def set_status(client, admin_headers, order_id, status):
    return await client.patch(
        f"/orders/{order_id}/status", json={"status": status}, headers=admin_headers
    )


# --- Checkout ---


async def test_checkout_creates_pending_order(client, customer_headers, make_product):
    product = await make_product(price="1499.99", stock=5)
    await add_to_cart(client, customer_headers, product["id"], 2)

    resp = await checkout(client, customer_headers)

    assert resp.status_code == 201
    order = resp.json()
    assert order["status"] == "pending"
    assert Decimal(order["total"]) == Decimal("2999.98")
    assert order["items"] == [
        {
            "product_id": product["id"],
            "product_name": "ThinkPad X1",
            "unit_price": "1499.99",
            "quantity": 2,
            "line_total": "2999.98",
        }
    ]
    assert await stock_of(client, "thinkpad-x1") == 3  # reserved
    assert (await client.get("/cart", headers=customer_headers)).json()["items"] == []


async def test_checkout_sends_confirmation_email(client, customer_headers, make_product):
    product = await make_product()
    await add_to_cart(client, customer_headers, product["id"])
    order = (await checkout(client, customer_headers)).json()

    assert len(OUTBOX) == 1
    email = OUTBOX[0]
    assert email.to == "customer@example.com"
    assert email.subject == f"Order #{order['id']} received"
    assert "ThinkPad X1 x1" in email.body


async def test_checkout_empty_cart(client, customer_headers):
    resp = await checkout(client, customer_headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Cart is empty"


@pytest.mark.parametrize(
    "override",
    [
        {"phone": "0501234567"},
        {"phone": "+38050123"},
        {"contact_name": ""},
        {"shipping_address": "x"},
    ],
    ids=["phone-no-prefix", "phone-short", "empty-name", "short-address"],
)
async def test_checkout_validation(client, customer_headers, make_product, override):
    product = await make_product()
    await add_to_cart(client, customer_headers, product["id"])
    assert (await checkout(client, customer_headers, **override)).status_code == 422


async def test_checkout_fails_when_stock_ran_out(
    client, customer_headers, admin_headers, make_product
):
    product = await make_product(stock=5)
    await add_to_cart(client, customer_headers, product["id"], 4)
    await client.patch(f"/products/{product['id']}", json={"stock": 1}, headers=admin_headers)

    resp = await checkout(client, customer_headers)

    assert resp.status_code == 409
    assert resp.json()["detail"]["problems"] == [
        {"product_id": product["id"], "issue": "insufficient_stock", "requested": 4, "available": 1}
    ]
    assert await stock_of(client, "thinkpad-x1") == 1  # nothing reserved
    # The cart survives a failed checkout so the customer can fix it
    assert len((await client.get("/cart", headers=customer_headers)).json()["items"]) == 1


async def test_checkout_fails_for_deactivated_product(
    client, customer_headers, admin_headers, make_product
):
    product = await make_product()
    await add_to_cart(client, customer_headers, product["id"])
    await client.patch(
        f"/products/{product['id']}", json={"is_active": False}, headers=admin_headers
    )

    resp = await checkout(client, customer_headers)
    assert resp.status_code == 409
    assert resp.json()["detail"]["problems"][0]["issue"] == "unavailable"


async def test_order_keeps_price_snapshot(client, admin_headers, customer_headers, order):
    product_id = order["items"][0]["product_id"]
    await client.patch(f"/products/{product_id}", json={"price": "1.00"}, headers=admin_headers)

    again = (await client.get(f"/orders/{order['id']}", headers=customer_headers)).json()
    assert again["items"][0]["unit_price"] == order["items"][0]["unit_price"]
    assert again["total"] == order["total"]


async def test_last_item_cannot_be_sold_twice(client, login_as, make_product):
    """Two buyers hit checkout at the same moment for the last unit in stock."""
    product = await make_product(stock=1)
    buyers = [await login_as(f"buyer{i}@example.com") for i in range(2)]
    for headers in buyers:
        await add_to_cart(client, headers, product["id"])

    results = await asyncio.gather(*(checkout(client, headers) for headers in buyers))

    assert sorted(r.status_code for r in results) == [201, 409]
    assert await stock_of(client, "thinkpad-x1") == 0


async def test_many_buyers_never_oversell(client, login_as, make_product):
    product = await make_product(stock=3)
    buyers = [await login_as(f"buyer{i}@example.com") for i in range(6)]
    for headers in buyers:
        await add_to_cart(client, headers, product["id"])

    results = await asyncio.gather(*(checkout(client, headers) for headers in buyers))

    assert [r.status_code for r in results].count(201) == 3
    assert await stock_of(client, "thinkpad-x1") == 0


# --- Reading orders ---


async def test_customer_sees_only_own_orders(client, login_as, order, customer_headers):
    stranger = await login_as("stranger@example.com")

    mine = (await client.get("/orders", headers=customer_headers)).json()
    assert [o["id"] for o in mine["items"]] == [order["id"]]
    assert (await client.get("/orders", headers=stranger)).json()["total"] == 0
    # Not 403: we don't confirm that someone else's order exists
    assert (await client.get(f"/orders/{order['id']}", headers=stranger)).status_code == 404


async def test_admin_lists_all_orders(client, admin_headers, customer_headers, order):
    assert (await client.get("/orders?all_users=true", headers=customer_headers)).status_code == 403
    every = (await client.get("/orders?all_users=true", headers=admin_headers)).json()
    assert [o["id"] for o in every["items"]] == [order["id"]]


async def test_filter_orders_by_status(client, customer_headers, order):
    assert (await client.get("/orders?status=pending", headers=customer_headers)).json()[
        "total"
    ] == 1
    assert (await client.get("/orders?status=paid", headers=customer_headers)).json()["total"] == 0


# --- Cancellation ---


async def test_customer_cancels_pending_order(client, customer_headers, order):
    resp = await client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "cancelled"
    assert body["cancel_reason"] == "Cancelled by customer"
    assert body["cancelled_at"] is not None
    assert await stock_of(client, "thinkpad-x1") == 5  # back on the shelf
    assert [e.subject for e in OUTBOX] == [f"Order #{order['id']} cancelled"]


async def test_cancelling_twice_restocks_once(client, customer_headers, order):
    first = await client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)
    second = await client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)
    assert (first.status_code, second.status_code) == (200, 409)
    assert await stock_of(client, "thinkpad-x1") == 5


async def test_customer_cannot_cancel_paid_order(client, customer_headers, admin_headers, order):
    await set_status(client, admin_headers, order["id"], "paid")
    resp = await client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)
    assert resp.status_code == 409


async def test_customer_cannot_cancel_someone_elses_order(client, login_as, order):
    stranger = await login_as("stranger@example.com")
    resp = await client.post(f"/orders/{order['id']}/cancel", headers=stranger)
    assert resp.status_code == 404
    assert await stock_of(client, "thinkpad-x1") == 3


# --- Status machine (admin) ---


async def test_happy_path_lifecycle(client, admin_headers, order):
    for status in ["paid", "shipped", "completed"]:
        resp = await set_status(client, admin_headers, order["id"], status)
        assert resp.status_code == 200, resp.text
        assert resp.json()["status"] == status
    assert [e.subject.split()[-1] for e in OUTBOX] == ["paid", "shipped", "completed"]
    assert await stock_of(client, "thinkpad-x1") == 3  # sold, not returned


@pytest.mark.parametrize(
    ("path", "illegal"),
    [
        ([], "shipped"),  # can't ship before payment
        ([], "completed"),
        (["paid"], "pending"),  # no going back
        (["paid", "shipped"], "cancelled"),  # already on its way
        (["paid", "shipped", "completed"], "cancelled"),
        (["cancelled"], "paid"),  # cancelled is final
    ],
)
async def test_illegal_transitions(client, admin_headers, order, path, illegal):
    for status in path:
        assert (await set_status(client, admin_headers, order["id"], status)).status_code == 200
    resp = await set_status(client, admin_headers, order["id"], illegal)
    assert resp.status_code == 409


async def test_unknown_status_rejected(client, admin_headers, order):
    assert (await set_status(client, admin_headers, order["id"], "lost")).status_code == 422


async def test_admin_cancels_paid_order_and_restocks(client, admin_headers, order):
    await set_status(client, admin_headers, order["id"], "paid")
    resp = await set_status(client, admin_headers, order["id"], "cancelled")
    assert resp.json()["cancel_reason"] == "Cancelled by shop"
    assert await stock_of(client, "thinkpad-x1") == 5


async def test_customer_cannot_change_status(client, customer_headers, order):
    assert (await set_status(client, customer_headers, order["id"], "paid")).status_code == 403


async def test_status_change_on_unknown_order(client, admin_headers):
    assert (await set_status(client, admin_headers, 999, "paid")).status_code == 404


async def test_deleted_product_keeps_order_history(client, admin_headers, customer_headers, order):
    product_id = order["items"][0]["product_id"]
    assert (
        await client.delete(f"/products/{product_id}", headers=admin_headers)
    ).status_code == 204

    item = (await client.get(f"/orders/{order['id']}", headers=customer_headers)).json()["items"][0]
    assert item["product_id"] is None
    assert item["product_name"] == "ThinkPad X1"
    # And cancelling it doesn't blow up trying to restock a product that's gone
    resp = await client.post(f"/orders/{order['id']}/cancel", headers=customer_headers)
    assert resp.status_code == 200


# --- Expiry of unpaid orders (Celery beat task) ---


async def _age_order(order_id: int, minutes: int) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("UPDATE orders SET created_at = now() - make_interval(mins => :m) WHERE id = :id"),
            {"m": minutes, "id": order_id},
        )


async def test_unpaid_orders_expire(client, customer_headers, order):
    await _age_order(order["id"], 31)

    cancelled = await asyncio.to_thread(cancel_expired_orders)

    assert cancelled == [order["id"]]
    body = (await client.get(f"/orders/{order['id']}", headers=customer_headers)).json()
    assert body["status"] == "cancelled"
    assert body["cancel_reason"] == "Payment timeout"
    assert await stock_of(client, "thinkpad-x1") == 5
    assert "Payment timeout" in OUTBOX[0].body


async def test_fresh_and_paid_orders_do_not_expire(client, admin_headers, order):
    # `order` is fresh; make a second, old but paid one
    await _age_order(order["id"], 5)
    assert await asyncio.to_thread(cancel_expired_orders) == []

    await set_status(client, admin_headers, order["id"], "paid")
    await _age_order(order["id"], 120)
    assert await asyncio.to_thread(cancel_expired_orders) == []
    assert await stock_of(client, "thinkpad-x1") == 3


# --- Emails describe the event, not the current state ---


async def test_queued_email_reflects_event_not_current_status(client, admin_headers, order):
    """Regression: a "received" email processed after the order was already paid
    must still say "received" (the worker used to read the status at send time)."""
    from app.tasks import send_order_email

    await set_status(client, admin_headers, order["id"], "paid")
    OUTBOX.clear()

    # Simulate the "order received" task that sat in the queue until now
    await asyncio.to_thread(send_order_email, order["id"], "pending")

    assert [e.subject for e in OUTBOX] == [f"Order #{order['id']} received"]
    assert "Please pay within" in OUTBOX[0].body
