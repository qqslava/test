from app.db import SessionLocal
from app.demo import data, seed
from app.storage import get_storage


async def run_seed():
    async with SessionLocal() as session:
        return await seed.seed(session, get_storage())


async def test_seed_creates_catalog_and_is_idempotent(client, monkeypatch):
    # Drawing real pictures is slow; the seeding logic is what's under test here
    monkeypatch.setattr(seed, "render", lambda *a, **kw: b"\xff\xd8\xff fake jpeg")

    first = await run_seed()
    second = await run_seed()

    assert first["products"] == len(data.PRODUCTS)
    assert first["brands"] == len(data.BRANDS)
    assert all(n == 0 for n in second.values()), second

    roots = (await client.get("/categories/tree")).json()
    assert [r["slug"] for r in roots] == [c[0] for c in data.CATEGORIES]
    notebooks = next(r for r in roots if r["slug"] == "notebooks")
    assert notebooks["product_count"] == sum(
        1 for p in data.PRODUCTS if p[2] in {"ultrabooks", "gaming-notebooks", "study-notebooks"}
    )


async def test_seeded_data_is_consistent(client, monkeypatch):
    monkeypatch.setattr(seed, "render", lambda *a, **kw: b"\xff\xd8\xff fake jpeg")
    await run_seed()

    # Every spec code used by demo products is a known attribute
    codes = {a["code"] for a in (await client.get("/attributes")).json()}
    used = {code for p in data.PRODUCTS for code in p[10]}
    assert used <= codes

    facets = (await client.get("/products/facets", params={"category": "notebooks"})).json()
    ram = next(f for f in facets["specs"] if f["code"] == "ram_gb")
    assert {v["value"] for v in ram["values"]} >= {"8", "16", "32"}

    product = (await client.get("/products/rog-strix-g16")).json()
    assert len(product["images"]) == 2
    assert product["discount_percent"] == 8


async def test_seed_creates_order_history_without_pending(client, admin_headers, monkeypatch):
    monkeypatch.setattr(seed, "render", lambda *a, **kw: b"\xff\xd8\xff fake jpeg")
    first = await run_seed()
    assert first["orders"] > 0
    assert (await run_seed())["orders"] == 0  # idempotent

    stats = (await client.get("/admin/stats", headers=admin_headers)).json()
    assert stats["orders"]["by_status"]["pending"] == 0  # would expire right after seeding
    assert sum(d["orders"] for d in stats["orders"]["by_day"]) == first["orders"]
    assert float(stats["orders"]["revenue_30d"]) > 0
