"""Admin panel API: dashboard, customers, reviews, order search, image order, CSV."""

import csv
import io
from decimal import Decimal

import pytest

from app.models import Role
from tests.test_images import upload
from tests.test_orders import add_to_cart, checkout

ADMIN_ENDPOINTS = [
    ("GET", "/admin/stats"),
    ("GET", "/admin/orders"),
    ("GET", "/admin/orders/1"),
    ("GET", "/admin/users"),
    ("PATCH", "/admin/users/1"),
    ("GET", "/admin/reviews"),
    ("GET", "/admin/products/export.csv"),
    ("POST", "/admin/products/import"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_ENDPOINTS)
async def test_admin_endpoints_require_admin(client, customer_headers, method, path):
    assert (await client.request(method, path)).status_code == 401
    assert (await client.request(method, path, headers=customer_headers)).status_code == 403


# --- Dashboard ---


async def test_stats(client, admin_headers, customer_headers, make_product):
    a = await make_product(slug="a", stock=10, price="100.00")
    await make_product(slug="b", stock=0)
    await make_product(slug="c", stock=3)
    await make_product(slug="d", is_active=False)

    await add_to_cart(client, customer_headers, a["id"], 2)
    order = (await checkout(client, customer_headers)).json()
    await client.patch(
        f"/orders/{order['id']}/status", json={"status": "paid"}, headers=admin_headers
    )
    await client.put(
        "/products/a/reviews/mine", json={"rating": 5, "text": "ok"}, headers=customer_headers
    )

    body = (await client.get("/admin/stats", headers=admin_headers)).json()
    assert body["products"] == {
        "total": 4,
        "active": 3,
        "hidden": 1,
        "out_of_stock": 1,
        "low_stock": 1,
    }
    assert body["orders"]["by_status"]["paid"] == 1
    assert body["orders"]["by_status"]["pending"] == 0
    assert body["orders"]["today"] == 1
    assert Decimal(body["orders"]["revenue_30d"]) == Decimal("200.00")
    days = body["orders"]["by_day"]
    assert len(days) == 14
    assert days[-1]["orders"] == 1 and Decimal(days[-1]["revenue"]) == Decimal("200.00")
    assert sum(d["orders"] for d in days) == 1
    assert body["customers"] == {"total": 1, "new_7d": 1}
    assert body["reviews"] == {"total": 1, "new_7d": 1}
    assert [p["slug"] for p in body["low_stock_items"]] == ["b", "c"]
    assert body["recent_orders"][0]["customer_email"] == "customer@example.com"


async def test_unpaid_and_cancelled_orders_bring_no_revenue(
    client, admin_headers, customer_headers, make_product
):
    product = await make_product(stock=10)
    await add_to_cart(client, customer_headers, product["id"])
    await checkout(client, customer_headers)  # stays pending
    await add_to_cart(client, customer_headers, product["id"])
    second = (await checkout(client, customer_headers)).json()
    await client.post(f"/orders/{second['id']}/cancel", headers=customer_headers)

    orders = (await client.get("/admin/stats", headers=admin_headers)).json()["orders"]
    assert Decimal(orders["revenue_30d"]) == 0
    assert orders["by_day"][-1]["orders"] == 2


# --- Orders ---


@pytest.fixture
async def two_orders(client, login_as, make_product):
    product = await make_product(stock=10)
    jane = await login_as("jane@example.com")
    bob = await login_as("bob@example.com")
    await add_to_cart(client, jane, product["id"])
    first = (await checkout(client, jane, contact_name="Jane Doe")).json()
    await add_to_cart(client, bob, product["id"])
    second = (await checkout(client, bob, contact_name="Bob Smith", phone="+380671112233")).json()
    return first, second


@pytest.mark.parametrize(
    ("q", "who"),
    [("jane@", "first"), ("smith", "second"), ("0671112233", "second"), ("#{first}", "first")],
)
async def test_order_search(client, admin_headers, two_orders, q, who):
    first, second = two_orders
    picked = {"first": first, "second": second}[who]
    resp = await client.get(
        "/admin/orders", params={"q": q.format(first=first["id"])}, headers=admin_headers
    )
    body = resp.json()
    assert [o["id"] for o in body["items"]] == [picked["id"]]
    assert body["items"][0]["customer_email"] in ("jane@example.com", "bob@example.com")


async def test_order_list_filters_by_status(client, admin_headers, two_orders):
    first, _ = two_orders
    await client.patch(
        f"/orders/{first['id']}/status", json={"status": "paid"}, headers=admin_headers
    )
    body = (await client.get("/admin/orders?status=paid", headers=admin_headers)).json()
    assert body["total"] == 1 and body["items"][0]["id"] == first["id"]


async def test_get_order_with_customer_email(client, admin_headers, two_orders):
    first, _ = two_orders
    resp = await client.get(f"/admin/orders/{first['id']}", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["customer_email"] == "jane@example.com"
    assert (await client.get("/admin/orders/999999", headers=admin_headers)).status_code == 404


# --- Customers ---


async def test_list_and_search_users(client, admin_headers, login_as):
    await login_as("olena@example.com")
    await login_as("taras@example.com")
    body = (await client.get("/admin/users", headers=admin_headers)).json()
    assert body["total"] == 3  # + the admin
    body = (await client.get("/admin/users?q=olena", headers=admin_headers)).json()
    assert [u["email"] for u in body["items"]] == ["olena@example.com"]
    assert body["items"][0]["orders_count"] == 0
    body = (await client.get("/admin/users?role=admin", headers=admin_headers)).json()
    assert [u["email"] for u in body["items"]] == ["admin@example.com"]


async def _user_id(client, admin_headers, email):
    users = (await client.get(f"/admin/users?q={email}", headers=admin_headers)).json()
    return users["items"][0]["id"]


async def test_blocked_user_is_locked_out_immediately(client, admin_headers, customer_headers):
    user_id = await _user_id(client, admin_headers, "customer@example.com")
    resp = await client.patch(
        f"/admin/users/{user_id}", json={"is_active": False}, headers=admin_headers
    )
    assert resp.status_code == 200 and resp.json()["is_active"] is False
    # The access token they already hold stops working
    assert (await client.get("/users/me", headers=customer_headers)).status_code == 401


async def test_promote_to_admin(client, admin_headers, customer_headers):
    user_id = await _user_id(client, admin_headers, "customer@example.com")
    resp = await client.patch(
        f"/admin/users/{user_id}", json={"role": "admin"}, headers=admin_headers
    )
    assert resp.json()["role"] == Role.ADMIN
    assert (await client.get("/admin/stats", headers=customer_headers)).status_code == 200


@pytest.mark.parametrize("change", [{"role": "customer"}, {"is_active": False}])
async def test_admin_cannot_lock_themselves_out(client, admin_headers, change):
    me = (await client.get("/users/me", headers=admin_headers)).json()
    resp = await client.patch(f"/admin/users/{me['id']}", json=change, headers=admin_headers)
    assert resp.status_code == 409


async def test_update_unknown_user(client, admin_headers):
    resp = await client.patch("/admin/users/999999", json={"role": "admin"}, headers=admin_headers)
    assert resp.status_code == 404


# --- Reviews ---


async def test_review_moderation_list(client, admin_headers, login_as, make_product):
    await make_product(slug="laptop", name="Gaming Laptop")
    olena = await login_as("olena@example.com")
    taras = await login_as("taras@example.com")
    await client.put(
        "/products/laptop/reviews/mine", json={"rating": 1, "text": "spam!!!"}, headers=olena
    )
    await client.put(
        "/products/laptop/reviews/mine", json={"rating": 5, "text": "great"}, headers=taras
    )

    body = (await client.get("/admin/reviews", headers=admin_headers)).json()
    assert body["total"] == 2
    assert body["items"][0]["product"]["slug"] == "laptop"
    assert {r["user"]["email"] for r in body["items"]} == {
        "olena@example.com",
        "taras@example.com",
    }

    spam = (await client.get("/admin/reviews?q=spam", headers=admin_headers)).json()["items"]
    assert [r["rating"] for r in spam] == [1]
    assert (await client.get("/admin/reviews?rating=5", headers=admin_headers)).json()["total"] == 1

    await client.delete(f"/reviews/{spam[0]['id']}", headers=admin_headers)
    product = (await client.get("/products/laptop")).json()
    assert (product["rating_count"], Decimal(product["rating_avg"])) == (1, Decimal(5))


# --- Image order ---


async def test_reorder_images(client, admin_headers, make_product):
    product = await make_product()
    ids = [(await upload(client, product["id"], admin_headers)).json()["id"] for _ in range(3)]

    new_order = [ids[2], ids[0], ids[1]]
    resp = await client.put(
        f"/products/{product['id']}/images/order",
        json={"image_ids": new_order},
        headers=admin_headers,
    )
    assert resp.status_code == 200
    assert [img["id"] for img in resp.json()] == new_order
    fetched = (await client.get(f"/products/{product['slug']}")).json()
    assert [img["id"] for img in fetched["images"]] == new_order


@pytest.mark.parametrize("pick", ["missing_one", "foreign", "duplicate"])
async def test_reorder_must_list_every_image_once(client, admin_headers, make_product, pick):
    product = await make_product()
    ids = [(await upload(client, product["id"], admin_headers)).json()["id"] for _ in range(2)]
    image_ids = {
        "missing_one": ids[:1],
        "foreign": [ids[0], 999999],
        "duplicate": [ids[0], ids[0], ids[1]],
    }[pick]
    resp = await client.put(
        f"/products/{product['id']}/images/order",
        json={"image_ids": image_ids},
        headers=admin_headers,
    )
    assert resp.status_code == 422


# --- CSV ---


@pytest.fixture
async def ram(client, admin_headers):
    resp = await client.post(
        "/attributes", json={"code": "ram_gb", "name": "RAM", "unit": "GB"}, headers=admin_headers
    )
    return resp.json()


@pytest.fixture
async def asus(client, admin_headers):
    resp = await client.post(
        "/brands", json={"name": "ASUS", "slug": "asus"}, headers=admin_headers
    )
    return resp.json()


def _csv(rows: list[list], delimiter=",") -> bytes:
    out = io.StringIO()
    csv.writer(out, delimiter=delimiter).writerows(rows)
    return out.getvalue().encode()


async def _import(client, headers, content: bytes, dry_run=False):
    return await client.post(
        f"/admin/products/import?dry_run={str(dry_run).lower()}",
        files={"file": ("products.csv", content, "text/csv")},
        headers=headers,
    )


async def test_export_csv(client, admin_headers, make_product, ram, asus):
    await make_product(slug="x1", brand_id=asus["id"], old_price="1999.99", specs={"ram_gb": 16})
    resp = await client.get("/admin/products/export.csv", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "attachment" in resp.headers["content-disposition"]
    assert resp.content.startswith("﻿".encode())  # BOM for Excel
    rows = list(csv.DictReader(io.StringIO(resp.text.lstrip("﻿"))))
    assert rows == [
        {
            "slug": "x1",
            "name": "ThinkPad X1",
            "category": "laptops",
            "brand": "asus",
            "price": "1499.99",
            "old_price": "1999.99",
            "stock": "5",
            "is_active": "true",
            "description": "Business laptop",
            "spec.ram_gb": "16",
        }
    ]


async def test_export_with_semicolons_for_excel(client, admin_headers, make_product):
    await make_product()
    resp = await client.get("/admin/products/export.csv?delimiter=semicolon", headers=admin_headers)
    assert resp.text.lstrip("﻿").startswith("slug;name;category")


async def test_import_creates_and_updates(client, admin_headers, make_product, ram, asus):
    await make_product(slug="x1", stock=5, specs={"ram_gb": 8})
    content = _csv(
        [
            ["slug", "name", "category", "brand", "price", "stock", "spec.ram_gb"],
            ["x1", "", "", "asus", "1299.00", "7", "16"],  # update, name kept
            ["zenbook", "ZenBook 14", "laptops", "asus", "999,50", "3", ""],  # create
        ]
    )
    report = (await _import(client, admin_headers, content)).json()
    assert report == {
        "dry_run": False,
        "applied": True,
        "rows": 2,
        "created": 1,
        "updated": 1,
        "errors": [],
    }

    x1 = (await client.get("/products/x1")).json()
    assert x1["name"] == "ThinkPad X1"
    assert (x1["price"], x1["stock"], x1["brand"]["slug"]) == ("1299.00", 7, "asus")
    assert x1["specs"] == {"ram_gb": 16}
    zen = (await client.get("/products/zenbook")).json()
    assert zen["price"] == "999.50"  # decimal comma from Excel accepted
    assert zen["specs"] == {}


async def test_import_semicolon_file_with_bom(client, admin_headers, category):
    content = "﻿".encode() + _csv(
        [["slug", "name", "category", "price"], ["a", "Товар", "laptops", "10"]], delimiter=";"
    )
    report = (await _import(client, admin_headers, content)).json()
    assert report["applied"] is True and report["created"] == 1


async def test_dry_run_writes_nothing(client, admin_headers, category):
    content = _csv([["slug", "name", "category", "price"], ["a", "A", "laptops", "10"]])
    report = (await _import(client, admin_headers, content, dry_run=True)).json()
    assert (report["dry_run"], report["applied"], report["created"]) == (True, False, 1)
    assert (await client.get("/products/a")).status_code == 404


async def test_import_is_all_or_nothing(client, admin_headers, category):
    content = _csv(
        [
            ["slug", "name", "category", "price", "stock"],
            ["good", "Good", "laptops", "10", "1"],
            ["bad-price", "Bad", "laptops", "abc", "1"],
            ["no-category", "Bad", "nope", "10", "1"],
            ["Bad Slug", "Bad", "laptops", "10", "1"],
            ["new-without-price", "Bad", "laptops", "", "1"],
            ["good", "Again", "laptops", "10", "1"],
            ["neg", "Bad", "laptops", "10", "-1"],
        ]
    )
    report = (await _import(client, admin_headers, content)).json()
    assert report["applied"] is False
    assert (report["created"], report["updated"]) == (0, 0)
    assert [e["row"] for e in report["errors"]] == [3, 4, 5, 6, 7, 8]
    messages = {e["row"]: e["message"] for e in report["errors"]}
    assert "price is not a number" in messages[3]
    assert "unknown category" in messages[4]
    assert "duplicate slug" in messages[7]
    assert (await client.get("/products/good")).status_code == 404


@pytest.mark.parametrize(
    ("header", "message"),
    [
        (["name", "price"], "Missing required column: slug"),
        (["slug", "colour"], "Unknown columns: colour"),
        (["slug", "spec.weight"], "Unknown characteristics: weight"),
    ],
)
async def test_import_rejects_bad_header(client, admin_headers, header, message):
    report = (await _import(client, admin_headers, _csv([header, ["x"] * len(header)]))).json()
    assert report["applied"] is False
    assert report["errors"][0]["message"] == message


async def test_import_keeps_old_price_above_price(client, admin_headers, make_product):
    await make_product(slug="x1", price="1000.00", old_price="1200.00")
    content = _csv([["slug", "price"], ["x1", "1300.00"]])
    report = (await _import(client, admin_headers, content)).json()
    assert report["errors"][0]["message"] == "old_price must be greater than price"


async def test_export_then_import_round_trip(client, admin_headers, make_product, ram, asus):
    await make_product(slug="x1", brand_id=asus["id"], specs={"ram_gb": 16})
    exported = (await client.get("/admin/products/export.csv", headers=admin_headers)).content
    report = (await _import(client, admin_headers, exported)).json()
    assert (report["applied"], report["updated"], report["errors"]) == (True, 1, [])
    assert (await client.get("/products/x1")).json()["specs"] == {"ram_gb": 16}


async def test_import_rejects_non_utf8(client, admin_headers):
    report = (await _import(client, admin_headers, "slug\nтовар".encode("cp1251"))).json()
    assert report["errors"][0]["message"] == "File must be UTF-8 encoded CSV"
