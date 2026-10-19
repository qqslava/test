"""Catalog 2.0: category tree, brands, attributes (characteristics), filters and facets."""

from decimal import Decimal

import pytest

# --- helpers ---


async def make_category(client, headers, name, slug, parent_id=None, **extra):
    resp = await client.post(
        "/categories",
        json={"name": name, "slug": slug, "parent_id": parent_id, **extra},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def make_brand(client, headers, name, slug):
    resp = await client.post("/brands", json={"name": name, "slug": slug}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


async def make_attribute(client, headers, code, name, unit=None, filterable=True, position=0):
    resp = await client.post(
        "/attributes",
        json={
            "code": code,
            "name": name,
            "unit": unit,
            "filterable": filterable,
            "position": position,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def make_product(client, headers, category_id, slug, **extra):
    body = {"category_id": category_id, "name": slug.title(), "slug": slug, "price": "100.00"}
    resp = await client.post("/products", json=body | extra, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture
async def tree(client, admin_headers):
    """computers -> laptops -> gaming-laptops ; computers -> monitors ; phones"""
    computers = await make_category(client, admin_headers, "Computers", "computers", icon="cpu")
    laptops = await make_category(client, admin_headers, "Laptops", "laptops", computers["id"])
    gaming = await make_category(client, admin_headers, "Gaming", "gaming-laptops", laptops["id"])
    monitors = await make_category(
        client, admin_headers, "Monitors", "monitors", computers["id"], position=5
    )
    phones = await make_category(client, admin_headers, "Phones", "phones")
    return {
        "computers": computers,
        "laptops": laptops,
        "gaming": gaming,
        "monitors": monitors,
        "phones": phones,
    }


# --- Category tree ---


async def test_tree_nests_categories_with_product_counts(client, admin_headers, tree):
    await make_product(client, admin_headers, tree["gaming"]["id"], "rog")
    await make_product(client, admin_headers, tree["laptops"]["id"], "thinkpad")
    await make_product(client, admin_headers, tree["monitors"]["id"], "lg-27")
    await make_product(client, admin_headers, tree["laptops"]["id"], "hidden", is_active=False)

    roots = (await client.get("/categories/tree")).json()

    by_slug = {r["slug"]: r for r in roots}
    assert set(by_slug) == {"computers", "phones"}
    computers = by_slug["computers"]
    # Counts roll up from every level below; inactive products don't count
    assert computers["product_count"] == 3
    laptops = next(c for c in computers["children"] if c["slug"] == "laptops")
    assert laptops["product_count"] == 2
    assert [c["slug"] for c in laptops["children"]] == ["gaming-laptops"]
    assert by_slug["phones"]["product_count"] == 0


async def test_category_detail_has_breadcrumbs_and_children(client, tree):
    gaming = (await client.get("/categories/gaming-laptops")).json()
    assert [b["slug"] for b in gaming["breadcrumbs"]] == ["computers", "laptops"]
    assert gaming["children"] == []

    computers = (await client.get("/categories/computers")).json()
    assert computers["breadcrumbs"] == []
    # Ordered by position, then name
    assert [c["slug"] for c in computers["children"]] == ["laptops", "monitors"]
    assert computers["icon"] == "cpu"


async def test_unknown_parent_rejected(client, admin_headers):
    resp = await client.post(
        "/categories", json={"name": "X", "slug": "x", "parent_id": 999}, headers=admin_headers
    )
    assert resp.status_code == 422


@pytest.mark.parametrize("new_parent", ["computers", "laptops", "gaming"])
async def test_category_cannot_move_inside_itself(client, admin_headers, tree, new_parent):
    resp = await client.patch(
        f"/categories/{tree['computers']['id']}",
        json={"parent_id": tree[new_parent]["id"]},
        headers=admin_headers,
    )
    assert resp.status_code == 409


async def test_move_category_and_back_to_top_level(client, admin_headers, tree):
    moved = await client.patch(
        f"/categories/{tree['monitors']['id']}",
        json={"parent_id": tree["phones"]["id"]},
        headers=admin_headers,
    )
    assert moved.json()["parent_id"] == tree["phones"]["id"]

    to_root = await client.patch(
        f"/categories/{tree['monitors']['id']}", json={"parent_id": None}, headers=admin_headers
    )
    assert to_root.status_code == 200
    assert to_root.json()["parent_id"] is None


async def test_cannot_delete_category_with_subcategories(client, admin_headers, tree):
    resp = await client.delete(f"/categories/{tree['laptops']['id']}", headers=admin_headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Category still has subcategories"


async def test_invalid_icon_rejected(client, admin_headers):
    resp = await client.post(
        "/categories", json={"name": "X", "slug": "x", "icon": "<svg>"}, headers=admin_headers
    )
    assert resp.status_code == 422


# --- Listing a category includes its subcategories ---


async def test_listing_includes_descendants(client, admin_headers, tree):
    await make_product(client, admin_headers, tree["gaming"]["id"], "rog")
    await make_product(client, admin_headers, tree["laptops"]["id"], "thinkpad")
    await make_product(client, admin_headers, tree["phones"]["id"], "pixel")

    async def slugs(category):
        resp = await client.get("/products", params={"category": category, "sort": "name"})
        return [p["slug"] for p in resp.json()["items"]]

    assert await slugs("computers") == ["rog", "thinkpad"]
    assert await slugs("laptops") == ["rog", "thinkpad"]
    assert await slugs("gaming-laptops") == ["rog"]
    assert await slugs("monitors") == []


async def test_unknown_category_gives_empty_result(client):
    resp = await client.get("/products", params={"category": "nope"})
    assert resp.status_code == 200
    assert resp.json()["total"] == 0


# --- Brands ---


async def test_brand_crud_and_product_brand(client, admin_headers, tree):
    asus = await make_brand(client, admin_headers, "ASUS", "asus")
    product = await make_product(
        client, admin_headers, tree["laptops"]["id"], "zenbook", brand_id=asus["id"]
    )
    assert product["brand"] == asus

    assert (
        await client.post("/brands", json={"name": "ASUS", "slug": "asus-2"}, headers=admin_headers)
    ).status_code == 409
    # In use -> can't delete
    assert (await client.delete(f"/brands/{asus['id']}", headers=admin_headers)).status_code == 409

    removed = await client.patch(
        f"/products/{product['id']}", json={"brand_id": None}, headers=admin_headers
    )
    assert removed.json()["brand"] is None
    assert (await client.delete(f"/brands/{asus['id']}", headers=admin_headers)).status_code == 204


async def test_unknown_brand_rejected(client, admin_headers, tree):
    resp = await client.post(
        "/products",
        json={
            "category_id": tree["laptops"]["id"],
            "name": "X",
            "slug": "x",
            "price": "1",
            "brand_id": 999,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 422


async def test_search_matches_brand_name(client, admin_headers, tree):
    lenovo = await make_brand(client, admin_headers, "Lenovo", "lenovo")
    await make_product(
        client, admin_headers, tree["laptops"]["id"], "x1-carbon", brand_id=lenovo["id"]
    )
    await make_product(client, admin_headers, tree["laptops"]["id"], "other")
    resp = await client.get("/products", params={"q": "lenovo"})
    assert [p["slug"] for p in resp.json()["items"]] == ["x1-carbon"]


# --- Attributes and specs ---


async def test_specs_are_validated_against_attributes(client, admin_headers, tree):
    await make_attribute(client, admin_headers, "ram_gb", "RAM", "GB")
    ok = await make_product(client, admin_headers, tree["laptops"]["id"], "a", specs={"ram_gb": 16})
    assert ok["specs"] == {"ram_gb": 16}

    bad = await client.post(
        "/products",
        json={
            "category_id": tree["laptops"]["id"],
            "name": "B",
            "slug": "b",
            "price": "1",
            "specs": {"ram_gb": 8, "warp_drive": True},
        },
        headers=admin_headers,
    )
    assert bad.status_code == 422
    assert bad.json()["detail"] == "Unknown attributes: warp_drive"


@pytest.mark.parametrize("code", ["RAM", "ram-gb", "1ram", ""])
async def test_attribute_code_format(client, admin_headers, code):
    resp = await client.post("/attributes", json={"code": code, "name": "X"}, headers=admin_headers)
    assert resp.status_code == 422


async def test_attribute_in_use_cannot_be_deleted(client, admin_headers, tree):
    ram = await make_attribute(client, admin_headers, "ram_gb", "RAM")
    await make_product(client, admin_headers, tree["laptops"]["id"], "a", specs={"ram_gb": 16})
    resp = await client.delete(f"/attributes/{ram['id']}", headers=admin_headers)
    assert resp.status_code == 409


async def test_attributes_listed_in_position_order(client, admin_headers):
    await make_attribute(client, admin_headers, "cpu", "CPU", position=2)
    await make_attribute(client, admin_headers, "ram_gb", "RAM", position=1)
    codes = [a["code"] for a in (await client.get("/attributes")).json()]
    assert codes == ["ram_gb", "cpu"]


# --- Discounts ---


async def test_discount_percent_and_sale_filter(client, admin_headers, tree):
    await make_product(
        client, admin_headers, tree["laptops"]["id"], "sale", price="75.00", old_price="100.00"
    )
    await make_product(client, admin_headers, tree["laptops"]["id"], "regular")

    sale = (await client.get("/products/sale")).json()
    assert sale["discount_percent"] == 25
    assert Decimal(sale["old_price"]) == Decimal("100.00")

    on_sale = (await client.get("/products", params={"on_sale": "true"})).json()
    assert [p["slug"] for p in on_sale["items"]] == ["sale"]


@pytest.mark.parametrize("old_price", ["100.00", "50.00"])
async def test_old_price_must_be_above_price(client, admin_headers, tree, old_price):
    resp = await client.post(
        "/products",
        json={
            "category_id": tree["laptops"]["id"],
            "name": "X",
            "slug": "x",
            "price": "100.00",
            "old_price": old_price,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 422


async def test_raising_price_above_old_price_rejected(client, admin_headers, tree):
    product = await make_product(
        client, admin_headers, tree["laptops"]["id"], "x", price="80.00", old_price="100.00"
    )
    resp = await client.patch(
        f"/products/{product['id']}", json={"price": "120.00"}, headers=admin_headers
    )
    assert resp.status_code == 422
    # Removing the old price together with the raise is fine
    resp = await client.patch(
        f"/products/{product['id']}",
        json={"price": "120.00", "old_price": None},
        headers=admin_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["discount_percent"] is None


async def test_sort_by_discount(client, admin_headers, tree):
    cat = tree["laptops"]["id"]
    await make_product(client, admin_headers, cat, "ten", price="90.00", old_price="100.00")
    await make_product(client, admin_headers, cat, "half", price="50.00", old_price="100.00")
    await make_product(client, admin_headers, cat, "full")
    resp = await client.get("/products", params={"sort": "discount"})
    assert [p["slug"] for p in resp.json()["items"]] == ["half", "ten", "full"]


# --- Spec filters and facets ---


@pytest.fixture
async def laptops(client, admin_headers, tree):
    """Five laptops: brands x RAM x screen, one discounted, one out of stock."""
    await make_attribute(client, admin_headers, "ram_gb", "RAM", "GB", position=1)
    await make_attribute(client, admin_headers, "screen_in", "Screen", '"', position=2)
    await make_attribute(client, admin_headers, "cpu", "CPU", filterable=False, position=3)
    asus = await make_brand(client, admin_headers, "ASUS", "asus")
    lenovo = await make_brand(client, admin_headers, "Lenovo", "lenovo")
    cat = tree["laptops"]["id"]
    gaming = tree["gaming"]["id"]

    async def laptop(slug, brand, ram, screen, price, **extra):
        return await make_product(
            client,
            admin_headers,
            extra.pop("category", cat),
            slug,
            brand_id=brand["id"],
            price=price,
            stock=extra.pop("stock", 5),
            specs={"ram_gb": ram, "screen_in": screen, "cpu": "Core i5"},
            **extra,
        )

    await laptop("asus-8", asus, 8, 15.6, "500.00")
    await laptop("asus-16", asus, 16, 15.6, "800.00", old_price="900.00")
    await laptop("asus-32", asus, 32, 16, "1500.00", category=gaming)
    await laptop("lenovo-16", lenovo, 16, 14, "900.00")
    await laptop("lenovo-32", lenovo, 32, 14, "1200.00", stock=0)


async def _slugs(client, params) -> list[str]:
    # A list of pairs allows repeated keys: [("brand", "a"), ("brand", "b")]
    pairs = list(params.items()) if isinstance(params, dict) else list(params)
    resp = await client.get("/products", params=[*pairs, ("sort", "name")])
    assert resp.status_code == 200, resp.text
    return [p["slug"] for p in resp.json()["items"]]


async def test_filter_by_brand(client, laptops):
    assert await _slugs(client, {"brand": "lenovo"}) == ["lenovo-16", "lenovo-32"]
    both = await _slugs(client, [("brand", "lenovo"), ("brand", "asus")])
    assert len(both) == 5


async def test_filter_by_spec_values_or_within_and_across(client, laptops):
    # Values of one characteristic are OR-ed...
    assert await _slugs(client, [("spec.ram_gb", "16"), ("spec.ram_gb", "32")]) == [
        "asus-16",
        "asus-32",
        "lenovo-16",
        "lenovo-32",
    ]
    # ...different characteristics are AND-ed
    assert await _slugs(client, [("spec.ram_gb", "16"), ("spec.screen_in", "14")]) == ["lenovo-16"]


async def test_unknown_spec_filter_matches_nothing(client, laptops):
    assert await _slugs(client, {"spec.flux_capacitor": "1"}) == []


async def _facets(client, params) -> dict:
    resp = await client.get("/products/facets", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _counts(facet_values) -> dict:
    return {v["value"]: v["count"] for v in facet_values}


async def test_facets_without_filters(client, laptops):
    facets = await _facets(client, {"category": "laptops"})

    assert facets["total"] == 5
    assert _counts(facets["brands"]) == {"asus": 3, "lenovo": 2}
    specs = {f["code"]: f for f in facets["specs"]}
    # Non-filterable attributes (cpu) don't become facets
    assert set(specs) == {"ram_gb", "screen_in"}
    # Numeric values are sorted numerically, not as strings ("8" < "16" < "32")
    assert [v["value"] for v in specs["ram_gb"]["values"]] == ["8", "16", "32"]
    assert _counts(specs["ram_gb"]["values"]) == {"8": 1, "16": 2, "32": 2}
    assert specs["ram_gb"]["unit"] == "GB"
    assert facets["price"] == {"min": "500.00", "max": "1500.00"}
    assert facets["on_sale"] == 1


async def test_facet_ignores_its_own_filter_but_applies_others(client, laptops):
    facets = await _facets(client, {"category": "laptops", "brand": "lenovo"})

    assert facets["total"] == 2
    # Brand facet still offers ASUS with its full count, so it can be added to the selection
    assert _counts(facets["brands"]) == {"asus": 3, "lenovo": 2}
    # Other facets are narrowed down to Lenovo only
    ram = next(f for f in facets["specs"] if f["code"] == "ram_gb")
    assert _counts(ram["values"]) == {"16": 1, "32": 1}


async def test_spec_facet_with_price_filter(client, laptops):
    facets = await _facets(client, {"category": "laptops", "max_price": "900"})
    ram = next(f for f in facets["specs"] if f["code"] == "ram_gb")
    assert _counts(ram["values"]) == {"8": 1, "16": 2}
    # The price range ignores the price filter itself, so the slider keeps its full span
    assert facets["price"] == {"min": "500.00", "max": "1500.00"}


async def test_facets_hide_inactive_products(client, admin_headers, laptops, tree):
    await make_product(
        client,
        admin_headers,
        tree["laptops"]["id"],
        "draft",
        is_active=False,
        specs={"ram_gb": 64},
    )
    facets = await _facets(client, {"category": "laptops"})
    ram = next(f for f in facets["specs"] if f["code"] == "ram_gb")
    assert "64" not in _counts(ram["values"])


async def test_facets_for_unknown_category(client):
    facets = await _facets(client, {"category": "nope"})
    assert facets["total"] == 0
    assert facets["brands"] == []
