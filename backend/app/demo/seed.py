"""Fills an empty (or partially filled) shop with the demo catalog.

Idempotent: everything is matched by slug/code/email, existing rows are left alone,
so running it twice is safe and won't duplicate anything.
"""

import random
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.demo import data
from app.demo.images import render
from app.models import Attribute, Brand, Category, Product, ProductImage, Review, User
from app.services.reviews import recalculate_rating
from app.storage import Storage

DEMO_PASSWORD = "demo-password-123"


async def _get_or_create(session: AsyncSession, model, lookup: dict, defaults: dict):
    existing = await session.scalar(select(model).filter_by(**lookup))
    if existing is not None:
        return existing, False
    obj = model(**lookup, **defaults)
    session.add(obj)
    await session.flush()
    return obj, True


async def seed(session: AsyncSession, storage: Storage) -> dict[str, int]:
    created = {"attributes": 0, "brands": 0, "categories": 0, "products": 0, "reviews": 0}
    rng = random.Random(42)  # deterministic: the same demo shop every time

    for code, name, unit, filterable, position in data.ATTRIBUTES:
        _, new = await _get_or_create(
            session,
            Attribute,
            {"code": code},
            {"name": name, "unit": unit, "filterable": filterable, "position": position},
        )
        created["attributes"] += new

    brands: dict[str, Brand] = {}
    for name, slug in data.BRANDS:
        brands[slug], new = await _get_or_create(session, Brand, {"slug": slug}, {"name": name})
        created["brands"] += new

    categories: dict[str, Category] = {}
    for position, (slug, name, icon, description, children) in enumerate(data.CATEGORIES):
        root, new = await _get_or_create(
            session,
            Category,
            {"slug": slug},
            {"name": name, "icon": icon, "description": description, "position": position},
        )
        categories[slug] = root
        created["categories"] += new
        for child_position, (c_slug, c_name, c_icon, c_description) in enumerate(children):
            categories[c_slug], new = await _get_or_create(
                session,
                Category,
                {"slug": c_slug},
                {
                    "name": c_name,
                    "icon": c_icon,
                    "description": c_description,
                    "parent_id": root.id,
                    "position": child_position,
                },
            )
            created["categories"] += new

    customers: list[User] = []
    for email, full_name in data.DEMO_CUSTOMERS:
        user, _ = await _get_or_create(
            session,
            User,
            {"email": email},
            {"full_name": full_name, "hashed_password": hash_password(DEMO_PASSWORD)},
        )
        customers.append(user)
    await session.commit()

    for row in data.PRODUCTS:
        (slug, name, category, brand, price, old_price, stock, kind, accent, description, specs) = (
            row
        )
        if await session.scalar(select(Product.id).where(Product.slug == slug)):
            continue
        product = Product(
            slug=slug,
            name=name,
            category_id=categories[category].id,
            brand_id=brands[brand].id,
            price=Decimal(price),
            old_price=Decimal(old_price) if old_price else None,
            stock=stock,
            description=description,
            specs=specs,
        )
        session.add(product)
        await session.flush()

        for position in range(2):
            key = f"products/{product.id}/{uuid.uuid4().hex}.jpg"
            await storage.put(key, render(kind, accent, variant=position), "image/jpeg")
            session.add(ProductImage(product_id=product.id, key=key, position=position))

        # A few reviews from demo customers, mostly positive like a real shop
        for user in rng.sample(customers, rng.randint(0, 4)):
            rating = rng.choices([5, 4, 3, 2], weights=[6, 4, 2, 1])[0]
            session.add(
                Review(
                    product_id=product.id,
                    user_id=user.id,
                    rating=rating,
                    text=rng.choice(data.REVIEW_TEXTS[rating]),
                )
            )
            created["reviews"] += 1
        await session.flush()
        await recalculate_rating(session, product)
        await session.commit()
        created["products"] += 1

    return created
