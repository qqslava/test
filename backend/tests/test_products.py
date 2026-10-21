from decimal import Decimal

import pytest


async def test_create_product(make_product, category):
    product = await make_product()
    assert product["slug"] == "thinkpad-x1"
    assert Decimal(product["price"]) == Decimal("1499.99")
    assert product["category"] == {k: category[k] for k in ("id", "name", "slug")}
    assert product["images"] == []


async def test_create_requires_admin(client, customer_headers, category):
    body = {"category_id": category["id"], "name": "X", "slug": "x", "price": "1.00"}
    assert (await client.post("/products", json=body)).status_code == 401
    assert (await client.post("/products", json=body, headers=customer_headers)).status_code == 403


@pytest.mark.parametrize(
    "override",
    [
        {"price": "0"},
        {"price": "-5"},
        {"price": "10.999"},  # more than 2 decimal places
        {"stock": -1},
        {"slug": "Bad Slug"},
        {"name": ""},
    ],
    ids=[
        "zero-price",
        "negative-price",
        "price-precision",
        "negative-stock",
        "bad-slug",
        "empty-name",
    ],
)
async def test_create_validation(client, admin_headers, category, override):
    body = {"category_id": category["id"], "name": "X", "slug": "x", "price": "1.00"} | override
    resp = await client.post("/products", json=body, headers=admin_headers)
    assert resp.status_code == 422


async def test_create_with_unknown_category_is_422(client, admin_headers):
    body = {"category_id": 999, "name": "X", "slug": "x", "price": "1.00"}
    resp = await client.post("/products", json=body, headers=admin_headers)
    assert resp.status_code == 422


async def test_duplicate_slug_is_conflict(make_product, client, admin_headers, category):
    await make_product()
    body = {"category_id": category["id"], "name": "Other", "slug": "thinkpad-x1", "price": "1"}
    assert (await client.post("/products", json=body, headers=admin_headers)).status_code == 409


async def test_get_by_slug(client, make_product):
    await make_product()
    resp = await client.get("/products/thinkpad-x1")
    assert resp.status_code == 200
    assert resp.json()["name"] == "ThinkPad X1"
    assert (await client.get("/products/nope")).status_code == 404


async def test_update_product(client, admin_headers, make_product):
    product = await make_product()
    resp = await client.patch(
        f"/products/{product['id']}",
        json={"price": "1299.00", "stock": 0},
        headers=admin_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert Decimal(body["price"]) == Decimal("1299.00")
    assert body["stock"] == 0
    assert body["name"] == "ThinkPad X1"  # untouched fields stay as they were
    assert body["updated_at"] >= product["updated_at"]


async def test_update_rejects_negative_stock(client, admin_headers, make_product):
    product = await make_product()
    resp = await client.patch(
        f"/products/{product['id']}", json={"stock": -3}, headers=admin_headers
    )
    assert resp.status_code == 422


async def test_delete_product(client, admin_headers, make_product):
    product = await make_product()
    assert (
        await client.delete(f"/products/{product['id']}", headers=admin_headers)
    ).status_code == 204
    assert (await client.get("/products/thinkpad-x1")).status_code == 404


# --- Visibility of inactive products ---


async def test_inactive_product_hidden_from_public(client, make_product):
    await make_product(slug="hidden", is_active=False)
    assert (await client.get("/products/hidden")).status_code == 404
    assert (await client.get("/products")).json()["total"] == 0


async def test_inactive_product_hidden_from_customers(client, make_product, customer_headers):
    await make_product(slug="hidden", is_active=False)
    assert (await client.get("/products/hidden", headers=customer_headers)).status_code == 404


async def test_admin_can_open_inactive_product(client, make_product, admin_headers):
    await make_product(slug="hidden", is_active=False)
    assert (await client.get("/products/hidden", headers=admin_headers)).status_code == 200


async def test_storefront_listing_hides_inactive_even_for_admins(
    client, make_product, admin_headers
):
    await make_product(slug="hidden", is_active=False)
    assert (await client.get("/products", headers=admin_headers)).json()["total"] == 0


@pytest.mark.parametrize(
    ("visibility", "slugs"),
    [
        ("active", ["shown"]),
        ("hidden", ["hidden"]),
        ("all", ["hidden", "shown"]),
    ],
)
async def test_admin_visibility_filter(client, make_product, admin_headers, visibility, slugs):
    await make_product(slug="shown")
    await make_product(slug="hidden", is_active=False)
    resp = await client.get("/products", params={"visibility": visibility}, headers=admin_headers)
    assert sorted(p["slug"] for p in resp.json()["items"]) == slugs


async def test_visibility_filter_ignored_for_customers(client, make_product, customer_headers):
    await make_product(slug="hidden", is_active=False)
    resp = await client.get("/products", params={"visibility": "all"}, headers=customer_headers)
    assert resp.json()["total"] == 0


async def test_search_matches_slug(client, make_product):
    await make_product(slug="asus-x515", name="Laptop")
    assert (await client.get("/products", params={"q": "x515"})).json()["total"] == 1


# --- Listing: pagination, filters, search, sorting ---


@pytest.fixture
async def catalog(client, admin_headers, make_product):
    phones = (
        await client.post(
            "/categories", json={"name": "Phones", "slug": "phones"}, headers=admin_headers
        )
    ).json()
    await make_product(name="ThinkPad X1", slug="thinkpad-x1", price="1500.00", stock=5)
    await make_product(name="MacBook Air", slug="macbook-air", price="1200.00", stock=0)
    await make_product(
        name="Budget Laptop", slug="budget", price="400.00", stock=3, description="Cheap 100% deal"
    )
    await make_product(
        name="Pixel 9", slug="pixel-9", price="800.00", stock=7, category_id=phones["id"]
    )


async def _slugs(client, **params) -> list[str]:
    resp = await client.get("/products", params=params)
    assert resp.status_code == 200, resp.text
    return [p["slug"] for p in resp.json()["items"]]


async def test_pagination(client, catalog):
    first = (await client.get("/products", params={"limit": 3, "sort": "price_asc"})).json()
    second = (
        await client.get("/products", params={"limit": 3, "offset": 3, "sort": "price_asc"})
    ).json()
    assert first["total"] == second["total"] == 4
    assert [p["slug"] for p in first["items"]] == ["budget", "pixel-9", "macbook-air"]
    assert [p["slug"] for p in second["items"]] == ["thinkpad-x1"]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
async def test_pagination_bounds(client, params):
    assert (await client.get("/products", params=params)).status_code == 422


async def test_filter_by_category(client, catalog):
    assert await _slugs(client, category="phones") == ["pixel-9"]


async def test_filter_by_price_range(client, catalog):
    slugs = await _slugs(client, min_price=500, max_price=1300, sort="price_asc")
    assert slugs == ["pixel-9", "macbook-air"]


async def test_filter_in_stock(client, catalog):
    assert "macbook-air" not in await _slugs(client, in_stock=True)
    assert await _slugs(client, in_stock=False) == ["macbook-air"]


async def test_search_is_case_insensitive_and_covers_description(client, catalog):
    assert await _slugs(client, q="MACBOOK") == ["macbook-air"]
    assert await _slugs(client, q="cheap") == ["budget"]


async def test_search_treats_wildcards_literally(client, catalog):
    # "%" must not act as a LIKE wildcard that matches everything
    assert await _slugs(client, q="100%") == ["budget"]
    assert await _slugs(client, q="%") == ["budget"]


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("price_asc", ["budget", "pixel-9", "macbook-air", "thinkpad-x1"]),
        ("price_desc", ["thinkpad-x1", "macbook-air", "pixel-9", "budget"]),
        ("name", ["budget", "macbook-air", "pixel-9", "thinkpad-x1"]),
    ],
)
async def test_sorting(client, catalog, sort, expected):
    assert await _slugs(client, sort=sort) == expected


async def test_unknown_sort_rejected(client):
    assert (await client.get("/products", params={"sort": "random"})).status_code == 422


async def test_max_stock_filter(client, make_product):
    await make_product(slug="none", stock=0)
    await make_product(slug="few", stock=3)
    await make_product(slug="many", stock=50)
    resp = await client.get("/products", params={"max_stock": 5, "sort": "name"})
    assert sorted(p["slug"] for p in resp.json()["items"]) == ["few", "none"]


async def test_money_has_the_same_format_on_create_and_read(client, make_product):
    """Regression: POST used to echo the request values ("10", "12.5") while GET returned
    the stored ones ("10.00", "12.50"), so clients comparing strings saw two formats."""
    created = await make_product(slug="fmt", price=10, old_price="12.5")
    fetched = (await client.get("/products/fmt")).json()
    for field in ("price", "old_price", "rating_avg"):
        assert created[field] == fetched[field], field
    assert (created["price"], created["old_price"], created["rating_avg"]) == (
        "10.00",
        "12.50",
        "0.00",
    )
