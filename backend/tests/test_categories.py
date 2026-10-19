import pytest


async def test_anyone_can_list_and_get_categories(client, category):
    listed = await client.get("/categories")
    assert listed.status_code == 200
    assert [c["slug"] for c in listed.json()] == ["laptops"]

    one = await client.get("/categories/laptops")
    assert one.status_code == 200
    assert one.json()["name"] == "Laptops"


async def test_get_unknown_category_is_404(client):
    assert (await client.get("/categories/nope")).status_code == 404


async def test_create_requires_auth(client):
    resp = await client.post("/categories", json={"name": "Phones", "slug": "phones"})
    assert resp.status_code == 401


async def test_create_forbidden_for_customer(client, customer_headers):
    resp = await client.post(
        "/categories", json={"name": "Phones", "slug": "phones"}, headers=customer_headers
    )
    assert resp.status_code == 403


@pytest.mark.parametrize("field", ["name", "slug"])
async def test_duplicate_name_or_slug_is_conflict(client, admin_headers, category, field):
    body = {"name": "Phones", "slug": "phones"} | {field: category[field]}
    resp = await client.post("/categories", json=body, headers=admin_headers)
    assert resp.status_code == 409


@pytest.mark.parametrize("slug", ["Laptops", "with space", "кирилиця", "double--dash", "-edge", ""])
async def test_invalid_slug_rejected(client, admin_headers, slug):
    resp = await client.post(
        "/categories", json={"name": "Whatever", "slug": slug}, headers=admin_headers
    )
    assert resp.status_code == 422


async def test_update_category(client, admin_headers, category):
    resp = await client.patch(
        f"/categories/{category['id']}", json={"name": "Notebooks"}, headers=admin_headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert (body["id"], body["name"], body["slug"]) == (category["id"], "Notebooks", "laptops")


async def test_update_with_explicit_null_rejected(client, admin_headers, category):
    resp = await client.patch(
        f"/categories/{category['id']}", json={"name": None}, headers=admin_headers
    )
    assert resp.status_code == 422


async def test_delete_empty_category(client, admin_headers, category):
    resp = await client.delete(f"/categories/{category['id']}", headers=admin_headers)
    assert resp.status_code == 204
    assert (await client.get("/categories/laptops")).status_code == 404


async def test_cannot_delete_category_with_products(client, admin_headers, category, make_product):
    await make_product()
    resp = await client.delete(f"/categories/{category['id']}", headers=admin_headers)
    assert resp.status_code == 409


async def test_delete_unknown_category_is_404(client, admin_headers):
    assert (await client.delete("/categories/999", headers=admin_headers)).status_code == 404
