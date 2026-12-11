import asyncio
from decimal import Decimal

import pytest


async def review(client, headers, slug, rating, text=""):
    return await client.put(
        f"/products/{slug}/reviews/mine", json={"rating": rating, "text": text}, headers=headers
    )


async def rating_of(client, slug):
    product = (await client.get(f"/products/{slug}")).json()
    return Decimal(product["rating_avg"]), product["rating_count"]


async def test_create_review_updates_product_rating(client, customer_headers, make_product):
    await make_product()

    resp = await review(client, customer_headers, "thinkpad-x1", 4, "  Quiet and light  ")

    assert resp.status_code == 201
    body = resp.json()
    assert body["rating"] == 4
    assert body["text"] == "Quiet and light"
    assert body["is_mine"] is True
    assert body["author"] == "cu***"  # masked email when there's no full name
    assert await rating_of(client, "thinkpad-x1") == (Decimal("4"), 1)


async def test_second_put_updates_instead_of_duplicating(client, customer_headers, make_product):
    await make_product()
    await review(client, customer_headers, "thinkpad-x1", 2)
    resp = await review(client, customer_headers, "thinkpad-x1", 5)

    assert resp.status_code == 200
    assert (await client.get("/products/thinkpad-x1/reviews")).json()["total"] == 1
    assert await rating_of(client, "thinkpad-x1") == (Decimal("5"), 1)


async def test_average_over_several_customers(client, login_as, make_product):
    await make_product()
    for i, rating in enumerate([5, 4, 4]):
        await review(client, await login_as(f"r{i}@example.com"), "thinkpad-x1", rating)
    assert await rating_of(client, "thinkpad-x1") == (Decimal("4.33"), 3)


async def test_concurrent_reviews_keep_rating_consistent(client, login_as, make_product):
    """Ratings are recalculated under a row lock; parallel saves must not lose updates."""
    await make_product()
    users = [await login_as(f"p{i}@example.com") for i in range(5)]
    results = await asyncio.gather(*(review(client, h, "thinkpad-x1", 5) for h in users))
    assert all(r.status_code == 201 for r in results)
    assert await rating_of(client, "thinkpad-x1") == (Decimal("5"), 5)


async def test_delete_my_review_recalculates(client, login_as, make_product):
    await make_product()
    alice = await login_as("alice@example.com")
    bob = await login_as("bob@example.com")
    await review(client, alice, "thinkpad-x1", 1)
    await review(client, bob, "thinkpad-x1", 5)

    resp = await client.delete("/products/thinkpad-x1/reviews/mine", headers=alice)

    assert resp.status_code == 204
    assert await rating_of(client, "thinkpad-x1") == (Decimal("5"), 1)
    again = await client.delete("/products/thinkpad-x1/reviews/mine", headers=alice)
    assert again.status_code == 404


async def test_reviews_list_newest_first_and_marks_mine(client, login_as, make_product):
    await make_product()
    alice = await login_as("alice@example.com")
    bob = await login_as("bob@example.com")
    await review(client, alice, "thinkpad-x1", 3, "first")
    await review(client, bob, "thinkpad-x1", 4, "second")

    page = (await client.get("/products/thinkpad-x1/reviews", headers=alice)).json()
    assert [(r["text"], r["is_mine"]) for r in page["items"]] == [
        ("second", False),
        ("first", True),
    ]

    anonymous = (await client.get("/products/thinkpad-x1/reviews")).json()
    assert not any(r["is_mine"] for r in anonymous["items"])


@pytest.mark.parametrize("rating", [0, 6, -1])
async def test_rating_bounds(client, customer_headers, make_product, rating):
    await make_product()
    assert (await review(client, customer_headers, "thinkpad-x1", rating)).status_code == 422


async def test_review_requires_login(client, make_product):
    await make_product()
    assert (await review(client, {}, "thinkpad-x1", 5)).status_code == 401


async def test_cannot_review_inactive_or_unknown_product(client, customer_headers, make_product):
    await make_product(slug="hidden", is_active=False)
    assert (await review(client, customer_headers, "hidden", 5)).status_code == 404
    assert (await review(client, customer_headers, "nope", 5)).status_code == 404


async def test_admin_moderates_review(client, admin_headers, customer_headers, make_product):
    await make_product()
    created = (await review(client, customer_headers, "thinkpad-x1", 1, "spam")).json()

    forbidden = await client.delete(f"/reviews/{created['id']}", headers=customer_headers)
    assert forbidden.status_code == 403

    resp = await client.delete(f"/reviews/{created['id']}", headers=admin_headers)
    assert resp.status_code == 204
    assert await rating_of(client, "thinkpad-x1") == (Decimal("0"), 0)


async def test_sort_by_rating(client, customer_headers, make_product):
    await make_product(slug="meh")
    await make_product(slug="great")
    await make_product(slug="unrated")
    await review(client, customer_headers, "meh", 2)
    await review(client, customer_headers, "great", 5)
    resp = await client.get("/products", params={"sort": "rating"})
    assert [p["slug"] for p in resp.json()["items"]] == ["great", "meh", "unrated"]
