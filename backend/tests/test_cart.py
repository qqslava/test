from decimal import Decimal

import pytest


async def put_item(client, headers, product_id, quantity):
    return await client.put(
        f"/cart/items/{product_id}", json={"quantity": quantity}, headers=headers
    )


async def test_cart_requires_auth(client):
    assert (await client.get("/cart")).status_code == 401


async def test_empty_cart(client, customer_headers):
    resp = await client.get("/cart", headers=customer_headers)
    assert resp.status_code == 200
    assert resp.json() == {"items": [], "total": "0.00", "items_count": 0, "can_checkout": False}


async def test_add_item_and_totals(client, customer_headers, make_product):
    a = await make_product(slug="a", price="100.50", stock=10)
    b = await make_product(slug="b", price="20.00", stock=10)

    await put_item(client, customer_headers, a["id"], 2)
    resp = await put_item(client, customer_headers, b["id"], 3)

    assert resp.status_code == 200
    cart = resp.json()
    assert [(i["product_id"], i["quantity"]) for i in cart["items"]] == [(a["id"], 2), (b["id"], 3)]
    assert Decimal(cart["items"][0]["line_total"]) == Decimal("201.00")
    assert Decimal(cart["total"]) == Decimal("261.00")
    assert cart["items_count"] == 5
    assert cart["can_checkout"] is True


async def test_put_replaces_quantity(client, customer_headers, make_product):
    product = await make_product(stock=10)
    await put_item(client, customer_headers, product["id"], 2)
    cart = (await put_item(client, customer_headers, product["id"], 7)).json()
    assert [i["quantity"] for i in cart["items"]] == [7]


async def test_cannot_add_more_than_in_stock(client, customer_headers, make_product):
    product = await make_product(stock=2)
    resp = await put_item(client, customer_headers, product["id"], 3)
    assert resp.status_code == 409
    assert "Only 2 left" in resp.json()["detail"]


@pytest.mark.parametrize("quantity", [0, -1, 100])
async def test_quantity_bounds(client, customer_headers, make_product, quantity):
    product = await make_product(stock=500)
    assert (await put_item(client, customer_headers, product["id"], quantity)).status_code == 422


async def test_cannot_add_unknown_or_inactive_product(client, customer_headers, make_product):
    hidden = await make_product(slug="hidden", is_active=False)
    assert (await put_item(client, customer_headers, 999, 1)).status_code == 404
    assert (await put_item(client, customer_headers, hidden["id"], 1)).status_code == 404


async def test_remove_item_and_clear(client, customer_headers, make_product):
    a = await make_product(slug="a")
    b = await make_product(slug="b")
    await put_item(client, customer_headers, a["id"], 1)
    await put_item(client, customer_headers, b["id"], 1)

    cart = (await client.delete(f"/cart/items/{a['id']}", headers=customer_headers)).json()
    assert [i["product_id"] for i in cart["items"]] == [b["id"]]

    assert (await client.delete("/cart", headers=customer_headers)).status_code == 204
    assert (await client.get("/cart", headers=customer_headers)).json()["items"] == []


async def test_cart_flags_stock_that_ran_out(client, customer_headers, admin_headers, make_product):
    product = await make_product(stock=5)
    await put_item(client, customer_headers, product["id"], 4)
    await client.patch(f"/products/{product['id']}", json={"stock": 2}, headers=admin_headers)

    cart = (await client.get("/cart", headers=customer_headers)).json()
    assert cart["items"][0]["issue"] == "insufficient_stock"
    assert cart["can_checkout"] is False
    assert Decimal(cart["total"]) == 0  # problematic lines don't count


async def test_cart_flags_deleted_product(client, customer_headers, admin_headers, make_product):
    product = await make_product()
    await put_item(client, customer_headers, product["id"], 1)
    await client.delete(f"/products/{product['id']}", headers=admin_headers)

    line = (await client.get("/cart", headers=customer_headers)).json()["items"][0]
    assert line["issue"] == "unavailable"
    assert line["product"] is None


async def test_cart_always_shows_current_price(
    client, customer_headers, admin_headers, make_product
):
    product = await make_product(price="100.00")
    await put_item(client, customer_headers, product["id"], 1)
    await client.patch(f"/products/{product['id']}", json={"price": "80.00"}, headers=admin_headers)
    cart = (await client.get("/cart", headers=customer_headers)).json()
    assert Decimal(cart["total"]) == Decimal("80.00")


async def test_carts_are_per_user(client, login_as, make_product):
    product = await make_product()
    alice = await login_as("alice@example.com")
    bob = await login_as("bob@example.com")
    await put_item(client, alice, product["id"], 1)
    assert (await client.get("/cart", headers=bob)).json()["items"] == []


async def test_empty_cart_total_has_two_decimals(client, customer_headers):
    assert (await client.get("/cart", headers=customer_headers)).json()["total"] == "0.00"
