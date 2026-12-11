"""Fills an empty (or partially filled) shop with the demo catalog.

Idempotent: everything is matched by slug/code/email, existing rows are left alone,
so running it twice is safe and won't duplicate anything.
"""

import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.demo import data
from app.demo.images import render
from app.models import (
    Attribute,
    Brand,
    Category,
    Order,
    OrderItem,
    OrderStatus,
    Product,
    ProductImage,
    Review,
    User,
)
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
    created = {
        "attributes": 0,
        "brands": 0,
        "categories": 0,
        "products": 0,
        "reviews": 0,
        "orders": 0,
    }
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

    created["orders"] = await _seed_orders(session, customers, rng)
    return created


# Older orders are further along: (max age in days, status weights)
ORDER_FLOW = [
    (2, {OrderStatus.PAID: 5, OrderStatus.CANCELLED: 1}),
    (5, {OrderStatus.SHIPPED: 5, OrderStatus.PAID: 1, OrderStatus.CANCELLED: 1}),
    (14, {OrderStatus.COMPLETED: 8, OrderStatus.SHIPPED: 1, OrderStatus.CANCELLED: 1}),
]


async def _seed_orders(session: AsyncSession, customers: list[User], rng: random.Random) -> int:
    """Two weeks of order history so the admin dashboard has something to show.

    No "pending" orders: they'd expire half an hour after seeding. Stock is taken
    for every order that wasn't cancelled, exactly like a real checkout would."""
    ids = [c.id for c in customers]
    if await session.scalar(select(Order.id).where(Order.user_id.in_(ids)).limit(1)):
        return 0  # already seeded

    products = list(
        await session.scalars(select(Product).where(Product.stock > 3).order_by(Product.id))
    )
    now = datetime.now(UTC)
    count = 0
    for _ in range(36):
        age = timedelta(days=rng.uniform(0, 12.9))  # stays inside the 14-day chart
        status = next(
            rng.choices(list(weights), weights=list(weights.values()))[0]
            for max_days, weights in ORDER_FLOW
            if age.days < max_days
        )
        user = rng.choice(customers)
        lines = rng.sample(products, rng.choices([1, 2, 3], weights=[6, 3, 1])[0])
        items = [
            OrderItem(
                product_id=p.id,
                product_name=p.name,
                unit_price=p.price,
                quantity=rng.choices([1, 2], weights=[5, 1])[0],
            )
            for p in lines
        ]
        created_at = now - age
        order = Order(
            user_id=user.id,
            status=status,
            total=sum(i.unit_price * i.quantity for i in items),
            contact_name=user.full_name or "Dmytro",
            phone=f"+38067{rng.randint(1000000, 9999999)}",
            shipping_address=f"{rng.choice(data.DEMO_CITIES)}, Nova Poshta #{rng.randint(1, 120)}",
            items=items,
            created_at=created_at,
            updated_at=created_at,
        )
        if status == OrderStatus.CANCELLED:
            order.cancelled_at = created_at + timedelta(hours=2)
            order.cancel_reason = "Cancelled by customer"
        else:
            for p, item in zip(lines, items, strict=True):
                p.stock = max(p.stock - item.quantity, 0)
        session.add(order)
        count += 1
    await session.commit()
    return count
