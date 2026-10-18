import logging
import uuid
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, OptionalUser, SessionDep, StorageDep
from app.config import get_settings
from app.models import Category, Product, ProductImage
from app.schemas.catalog import ProductCreate, ProductImageOut, ProductOut, ProductUpdate
from app.schemas.common import Page
from app.storage import StorageError

log = logging.getLogger(__name__)

router = APIRouter(prefix="/products", tags=["products"])

SLUG_CONFLICT = "Product with this slug already exists"
MAX_IMAGES_PER_PRODUCT = 10


class SortBy(StrEnum):
    NEWEST = "newest"
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    NAME = "name"


SORTING = {
    SortBy.NEWEST: (Product.created_at.desc(), Product.id.desc()),
    SortBy.PRICE_ASC: (Product.price.asc(), Product.id.asc()),
    SortBy.PRICE_DESC: (Product.price.desc(), Product.id.desc()),
    SortBy.NAME: (Product.name.asc(), Product.id.asc()),
}


def _with_relations(stmt):
    return stmt.options(selectinload(Product.category), selectinload(Product.images))


async def _load(session: SessionDep, product_id: int) -> Product:
    product = await session.scalar(_with_relations(select(Product).where(Product.id == product_id)))
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product


async def _ensure_category(session: SessionDep, category_id: int) -> None:
    if await session.get(Category, category_id) is None:
        raise HTTPException(422, "Category does not exist")


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# --- Read ---


@router.get("", response_model=Page[ProductOut])
async def list_products(
    session: SessionDep,
    user: OptionalUser,
    q: Annotated[
        str | None, Query(max_length=100, description="Search in name/description")
    ] = None,
    category: Annotated[str | None, Query(description="Category slug")] = None,
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    in_stock: bool | None = None,
    sort: SortBy = SortBy.NEWEST,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    filters = []
    if not (user and user.is_admin):
        filters.append(Product.is_active.is_(True))
    if q:
        pattern = f"%{_escape_like(q.strip())}%"
        filters.append(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Product.description.ilike(pattern, escape="\\"),
            )
        )
    if category:
        filters.append(Product.category.has(Category.slug == category))
    if min_price is not None:
        filters.append(Product.price >= min_price)
    if max_price is not None:
        filters.append(Product.price <= max_price)
    if in_stock is True:
        filters.append(Product.stock > 0)
    elif in_stock is False:
        filters.append(Product.stock == 0)

    total = await session.scalar(select(func.count()).select_from(Product).where(*filters))
    items = await session.scalars(
        _with_relations(select(Product))
        .where(*filters)
        .order_by(*SORTING[sort])
        .limit(limit)
        .offset(offset)
    )
    return {"items": list(items), "total": total or 0, "limit": limit, "offset": offset}


@router.get("/{slug}", response_model=ProductOut)
async def get_product(slug: str, session: SessionDep, user: OptionalUser) -> Product:
    product = await session.scalar(_with_relations(select(Product).where(Product.slug == slug)))
    # Inactive products are invisible to everyone but admins — same 404 as "doesn't exist"
    if product is None or (not product.is_active and not (user and user.is_admin)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product


# --- Write (admin) ---


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(body: ProductCreate, session: SessionDep, _: AdminUser) -> Product:
    await _ensure_category(session, body.category_id)
    product = Product(**body.model_dump())
    session.add(product)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, SLUG_CONFLICT) from None
    return await _load(session, product.id)


@router.patch("/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: int, body: ProductUpdate, session: SessionDep, _: AdminUser
) -> Product:
    product = await _load(session, product_id)
    changes = body.changes()
    if "category_id" in changes:
        await _ensure_category(session, changes["category_id"])
    for field, value in changes.items():
        setattr(product, field, value)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, SLUG_CONFLICT) from None
    session.expire_all()
    return await _load(session, product_id)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(
    product_id: int, session: SessionDep, storage: StorageDep, _: AdminUser
) -> Response:
    product = await _load(session, product_id)
    keys = [img.key for img in product.images]
    await session.delete(product)
    await session.commit()
    # DB first, files second: a leftover file is harmless, a DB row pointing to nothing is not
    for key in keys:
        try:
            await storage.delete(key)
        except StorageError:
            log.exception("Failed to delete object %s", key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Images (admin) ---

# Trust the file's magic bytes, not the client-supplied Content-Type
SIGNATURES = {
    b"\xff\xd8\xff": ("image/jpeg", ".jpg"),
    b"\x89PNG\r\n\x1a\n": ("image/png", ".png"),
}


def _sniff_image(head: bytes) -> tuple[str, str] | None:
    for magic, kind in SIGNATURES.items():
        if head.startswith(magic):
            return kind
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ("image/webp", ".webp")
    return None


@router.post(
    "/{product_id}/images",
    response_model=ProductImageOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_image(
    product_id: int, file: UploadFile, session: SessionDep, storage: StorageDep, _: AdminUser
) -> ProductImage:
    product = await _load(session, product_id)
    if len(product.images) >= MAX_IMAGES_PER_PRODUCT:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A product can have at most {MAX_IMAGES_PER_PRODUCT} images"
        )

    max_bytes = get_settings().max_image_size_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)  # never read more than we're willing to accept
    if len(data) > max_bytes:
        raise HTTPException(
            413,
            f"Image is larger than {get_settings().max_image_size_mb} MB",
        )
    kind = _sniff_image(data[:16])
    if kind is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only JPEG, PNG and WebP images are allowed"
        )
    content_type, ext = kind

    key = f"products/{product_id}/{uuid.uuid4().hex}{ext}"
    try:
        await storage.put(key, data, content_type)
    except StorageError:
        log.exception("Upload to storage failed")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Storage unavailable") from None

    position = max((img.position for img in product.images), default=-1) + 1
    image = ProductImage(product_id=product_id, key=key, position=position)
    session.add(image)
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        await storage.delete(key)  # don't leave an orphaned file behind
        raise
    return image


@router.delete("/{product_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_image(
    product_id: int, image_id: int, session: SessionDep, storage: StorageDep, _: AdminUser
) -> Response:
    image = await session.get(ProductImage, image_id)
    if image is None or image.product_id != product_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    key = image.key
    await session.delete(image)
    await session.commit()
    try:
        await storage.delete(key)
    except StorageError:
        log.exception("Failed to delete object %s", key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
