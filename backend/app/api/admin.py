"""Admin panel API: dashboard, customers, review moderation, order search, CSV import/export.

Catalog editing itself (products, images, categories, brands, characteristics) lives in the
regular resource routers; this module adds what only the back office needs.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import Date, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, SessionDep
from app.config import get_settings
from app.models import Order, OrderStatus, Product, Review, Role, User
from app.schemas.admin import (
    AdminOrderOut,
    AdminReviewOut,
    AdminUserOut,
    AdminUserUpdate,
    ImportReport,
    ImportRowError,
    LowStockItem,
    Stats,
)
from app.schemas.common import Page
from app.schemas.order import OrderOut
from app.services import product_csv

router = APIRouter(prefix="/admin", tags=["admin"])

# Orders that brought money in (cancelled and unpaid ones don't count)
REVENUE_STATUSES = (OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.COMPLETED)
MAX_CSV_BYTES = 5 * 1024 * 1024


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _order_out(order: Order, email: str) -> AdminOrderOut:
    return AdminOrderOut(**OrderOut.model_validate(order).model_dump(), customer_email=email)


# --- Dashboard ---


@router.get("/stats", response_model=Stats)
async def stats(session: SessionDep, _: AdminUser) -> Stats:
    settings = get_settings()
    low = settings.low_stock_threshold
    now = datetime.now(UTC)
    # "Today" and daily buckets in the shop's timezone, not UTC
    local_day = cast(func.timezone(settings.shop_timezone, Order.created_at), Date)
    today = await session.scalar(
        select(cast(func.timezone(settings.shop_timezone, func.now()), Date))
    )

    p = Product
    products = (
        await session.execute(
            select(
                func.count(),
                func.count().filter(p.is_active.is_(True)),
                func.count().filter(p.is_active.is_(True), p.stock == 0),
                func.count().filter(p.is_active.is_(True), p.stock > 0, p.stock <= low),
            )
        )
    ).one()

    by_status = dict(
        (await session.execute(select(Order.status, func.count()).group_by(Order.status))).all()
    )
    revenue_30d = await session.scalar(
        select(func.coalesce(func.sum(Order.total), 0)).where(
            Order.status.in_(REVENUE_STATUSES), Order.created_at >= now - timedelta(days=30)
        )
    )
    orders_today = await session.scalar(
        select(func.count()).select_from(Order).where(local_day == today)
    )

    first_day = today - timedelta(days=13)
    rows = (
        await session.execute(
            select(
                local_day.label("day"),
                func.count(),
                func.coalesce(func.sum(Order.total).filter(Order.status.in_(REVENUE_STATUSES)), 0),
            )
            .where(local_day >= first_day)
            .group_by("day")
        )
    ).all()
    per_day = {day: (count, revenue) for day, count, revenue in rows}
    by_day = []
    for i in range(14):
        day: date = first_day + timedelta(days=i)
        count, revenue = per_day.get(day, (0, Decimal(0)))
        by_day.append({"day": day, "orders": count, "revenue": revenue})

    week_ago = now - timedelta(days=7)
    customers_total, customers_new = (
        await session.execute(
            select(func.count(), func.count().filter(User.created_at >= week_ago)).where(
                User.role == Role.CUSTOMER
            )
        )
    ).one()
    reviews_total, reviews_new = (
        await session.execute(
            select(func.count(), func.count().filter(Review.created_at >= week_ago)).select_from(
                Review
            )
        )
    ).one()

    low_stock_items = await session.scalars(
        select(Product)
        .where(Product.is_active.is_(True), Product.stock <= low)
        .order_by(Product.stock, Product.name)
        .limit(8)
    )
    recent = (
        await session.execute(
            select(Order, User.email)
            .join(User, User.id == Order.user_id)
            .options(selectinload(Order.items))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .limit(6)
        )
    ).all()

    return Stats(
        products={
            "total": products[0],
            "active": products[1],
            "hidden": products[0] - products[1],
            "out_of_stock": products[2],
            "low_stock": products[3],
        },
        orders={
            "by_status": {s.value: by_status.get(s.value, 0) for s in OrderStatus},
            "today": orders_today or 0,
            "revenue_30d": revenue_30d,
            "by_day": by_day,
        },
        customers={"total": customers_total, "new_7d": customers_new},
        reviews={"total": reviews_total, "new_7d": reviews_new},
        low_stock_items=[
            LowStockItem.model_validate(p, from_attributes=True) for p in low_stock_items
        ],
        recent_orders=[_order_out(o, email) for o, email in recent],
    )


# --- Orders ---


@router.get("/orders", response_model=Page[AdminOrderOut])
async def list_orders(
    session: SessionDep,
    _: AdminUser,
    q: Annotated[
        str | None,
        Query(
            max_length=100,
            description="Email, name, phone or order number; #123 = exactly order 123",
        ),
    ] = None,
    status_filter: Annotated[OrderStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    filters = []
    if status_filter:
        filters.append(Order.status == status_filter)
    if q and q.strip():
        raw = q.strip()
        term = raw.lstrip("#№").strip()
        if raw[0] in "#№" and term.isdigit():
            # "#123" means exactly order 123
            filters.append(Order.id == int(term))
        else:
            pattern = f"%{_escape_like(term)}%"
            options = [
                User.email.ilike(pattern, escape="\\"),
                Order.contact_name.ilike(pattern, escape="\\"),
                Order.phone.ilike(pattern, escape="\\"),
            ]
            if term.isdigit():
                options.append(Order.id == int(term))
            filters.append(or_(*options))

    base = select(Order, User.email).join(User, User.id == Order.user_id).where(*filters)
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = (
        await session.execute(
            base.options(selectinload(Order.items))
            .order_by(Order.created_at.desc(), Order.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [_order_out(o, email) for o, email in rows],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


@router.get("/orders/{order_id}", response_model=AdminOrderOut)
async def get_order(order_id: int, session: SessionDep, _: AdminUser) -> AdminOrderOut:
    row = (
        await session.execute(
            select(Order, User.email)
            .join(User, User.id == Order.user_id)
            .where(Order.id == order_id)
            .options(selectinload(Order.items))
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return _order_out(*row)


# --- Customers ---


@router.get("/users", response_model=Page[AdminUserOut])
async def list_users(
    session: SessionDep,
    _: AdminUser,
    q: Annotated[str | None, Query(max_length=100, description="Email or name")] = None,
    role: Role | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    filters = []
    if role:
        filters.append(User.role == role)
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        filters.append(
            or_(User.email.ilike(pattern, escape="\\"), User.full_name.ilike(pattern, escape="\\"))
        )
    orders_count = (
        select(func.count()).where(Order.user_id == User.id).correlate(User).scalar_subquery()
    )
    total = await session.scalar(select(func.count()).select_from(User).where(*filters))
    rows = (
        await session.execute(
            select(User, orders_count)
            .where(*filters)
            .order_by(User.created_at.desc(), User.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return {
        "items": [_user_out(u, n) for u, n in rows],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


def _user_out(user: User, orders_count: int) -> AdminUserOut:
    return AdminUserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        orders_count=orders_count,
    )


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def update_user(
    user_id: int, body: AdminUserUpdate, session: SessionDep, me: AdminUser
) -> AdminUserOut:
    """Promote/demote or block a user. A blocked user is logged out on the next request:
    access tokens stop working immediately, refresh is refused."""
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    changes = body.changes()
    # An admin locking themselves out (or removing the last admin) is never intended
    if user.id == me.id and changes:
        raise HTTPException(status.HTTP_409_CONFLICT, "You can't change your own role or status")
    for name, value in changes.items():
        setattr(user, name, value)
    await session.commit()
    count = await session.scalar(select(func.count()).where(Order.user_id == user.id))
    return _user_out(user, count or 0)


# --- Reviews ---


@router.get("/reviews", response_model=Page[AdminReviewOut])
async def list_reviews(
    session: SessionDep,
    _: AdminUser,
    q: Annotated[str | None, Query(max_length=100, description="Text, product or author")] = None,
    rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    """All reviews, newest first. Delete one with DELETE /reviews/{id}."""
    filters = []
    if rating:
        filters.append(Review.rating == rating)
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        filters.append(
            or_(
                Review.text.ilike(pattern, escape="\\"),
                Product.name.ilike(pattern, escape="\\"),
                User.email.ilike(pattern, escape="\\"),
                User.full_name.ilike(pattern, escape="\\"),
            )
        )
    base = (
        select(Review, Product, User)
        .join(Product, Product.id == Review.product_id)
        .join(User, User.id == Review.user_id)
        .where(*filters)
    )
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = (
        await session.execute(
            base.order_by(Review.created_at.desc(), Review.id.desc()).limit(limit).offset(offset)
        )
    ).all()
    items = [
        AdminReviewOut(
            id=r.id,
            rating=r.rating,
            text=r.text,
            created_at=r.created_at,
            product={"id": p.id, "name": p.name, "slug": p.slug},
            user={"id": u.id, "email": u.email, "full_name": u.full_name},
        )
        for r, p, u in rows
    ]
    return {"items": items, "total": total or 0, "limit": limit, "offset": offset}


# --- CSV import / export ---


@router.get(
    "/products/export.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_products(
    session: SessionDep,
    _: AdminUser,
    delimiter: Annotated[
        Literal["comma", "semicolon"],
        Query(description="semicolon opens correctly in Excel with a Ukrainian locale"),
    ] = "comma",
) -> Response:
    content = await product_csv.export_csv(session, "," if delimiter == "comma" else ";")
    filename = f"products-{date.today().isoformat()}.csv"
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/products/import", response_model=ImportReport)
async def import_products(
    file: UploadFile,
    session: SessionDep,
    _: AdminUser,
    dry_run: Annotated[bool, Query(description="Only validate and report, write nothing")] = True,
) -> ImportReport:
    """Create and update products from a CSV (same columns as the export).
    All or nothing: with any error nothing is written. Run with dry_run=true first."""
    content = await file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise HTTPException(413, "CSV file is larger than 5 MB")

    result = await product_csv.import_csv(session, content, apply=not dry_run)
    applied = not dry_run and not result.errors
    if applied:
        try:
            await session.commit()
        except IntegrityError:
            # Another admin created one of these slugs in the meantime
            await session.rollback()
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Catalog changed during import, try again"
            ) from None
    else:
        await session.rollback()
    return ImportReport(
        dry_run=dry_run,
        applied=applied,
        rows=result.rows,
        created=result.created,
        updated=result.updated,
        errors=[ImportRowError(row=e.row, slug=e.slug, message=e.message) for e in result.errors],
    )
