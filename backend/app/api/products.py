import logging
import re
import uuid
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, UploadFile, status
from sqlalchemy import func, nulls_last, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, OptionalUser, SessionDep, StorageDep
from app.config import get_settings
from app.models import Attribute, Brand, Category, Product, ProductImage
from app.schemas.catalog import (
    Facets,
    ImageOrder,
    ProductCreate,
    ProductImageOut,
    ProductOut,
    ProductUpdate,
)
from app.schemas.common import Page
from app.services import catalog
from app.storage import StorageError

log = logging.getLogger(__name__)

router = APIRouter(prefix="/products", tags=["products"])

SLUG_CONFLICT = "Product with this slug already exists"
MAX_IMAGES_PER_PRODUCT = 10
SPEC_PARAM = re.compile(r"^spec\.([a-z][a-z0-9_]{0,39})$")


class Visibility(StrEnum):
    ACTIVE = "active"
    HIDDEN = "hidden"
    ALL = "all"


class SortBy(StrEnum):
    NEWEST = "newest"
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    NAME = "name"
    RATING = "rating"
    DISCOUNT = "discount"


SORTING = {
    SortBy.NEWEST: (Product.created_at.desc(), Product.id.desc()),
    SortBy.PRICE_ASC: (Product.price.asc(), Product.id.asc()),
    SortBy.PRICE_DESC: (Product.price.desc(), Product.id.desc()),
    SortBy.NAME: (Product.name.asc(), Product.id.asc()),
    SortBy.RATING: (
        Product.rating_avg.desc(),
        Product.rating_count.desc(),
        Product.id.desc(),
    ),
    # Biggest relative discount first; full-price products go last
    SortBy.DISCOUNT: (nulls_last((Product.price / Product.old_price).asc()), Product.id.desc()),
}


def _with_relations(stmt):
    return stmt.options(
        selectinload(Product.category),
        selectinload(Product.brand),
        selectinload(Product.images),
    )


async def _load(session: SessionDep, product_id: int) -> Product:
    product = await session.scalar(_with_relations(select(Product).where(Product.id == product_id)))
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product


async def _validate_refs(session: SessionDep, data: dict) -> None:
    """Check foreign keys and spec codes up front, for clear 422s instead of DB errors."""
    if "category_id" in data and await session.get(Category, data["category_id"]) is None:
        raise HTTPException(422, "Category does not exist")
    if data.get("brand_id") is not None and await session.get(Brand, data["brand_id"]) is None:
        raise HTTPException(422, "Brand does not exist")
    if data.get("specs"):
        known = set(
            await session.scalars(select(Attribute.code).where(Attribute.code.in_(data["specs"])))
        )
        unknown = sorted(set(data["specs"]) - known)
        if unknown:
            raise HTTPException(422, f"Unknown attributes: {', '.join(unknown)}")


# --- Filters shared by the list and facets endpoints ---


async def product_filters(
    request: Request,
    session: SessionDep,
    user: OptionalUser,
    q: Annotated[
        str | None, Query(max_length=100, description="Search in name, description, brand")
    ] = None,
    category: Annotated[
        str | None, Query(description="Category slug; includes its subcategories")
    ] = None,
    brand: Annotated[list[str], Query(description="Brand slugs, repeat for several")] = [],  # noqa: B006
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    in_stock: bool | None = None,
    max_stock: Annotated[
        int | None, Query(ge=0, description="Stock at most this (low-stock report)")
    ] = None,
    on_sale: bool = False,
    visibility: Annotated[
        Visibility,
        Query(description="Admins only: include hidden products. Ignored for everyone else"),
    ] = Visibility.ACTIVE,
) -> catalog.ProductFilters | None:
    """Builds filters from the query string. Characteristics are filtered with
    `spec.<code>=<value>` params, repeatable: ?spec.ram_gb=16&spec.ram_gb=32.
    Returns None when the category doesn't exist (the result is simply empty)."""
    specs: dict[str, list[str]] = {}
    for key, value in request.query_params.multi_items():
        match = SPEC_PARAM.match(key)
        if match:
            specs.setdefault(match.group(1), []).append(value)

    category_id = None
    if category:
        category_id = await session.scalar(select(Category.id).where(Category.slug == category))
        if category_id is None:
            return None

    return catalog.ProductFilters(
        q=q,
        category_id=category_id,
        brands=brand,
        specs=specs,
        min_price=min_price,
        max_price=max_price,
        in_stock=in_stock,
        max_stock=max_stock,
        on_sale=on_sale,
        # The storefront always shows active products, even to admins; the admin panel
        # asks for hidden ones explicitly
        visibility=visibility if user and user.is_admin else Visibility.ACTIVE,
    )


FiltersDep = Annotated[catalog.ProductFilters | None, Depends(product_filters)]


# --- Read ---


@router.get("", response_model=Page[ProductOut])
async def list_products(
    session: SessionDep,
    filters: FiltersDep,
    sort: SortBy = SortBy.NEWEST,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    if filters is None:
        return {"items": [], "total": 0, "limit": limit, "offset": offset}
    conditions = filters.conditions()
    total = await session.scalar(select(func.count()).select_from(Product).where(*conditions))
    items = await session.scalars(
        _with_relations(select(Product))
        .where(*conditions)
        .order_by(*SORTING[sort])
        .limit(limit)
        .offset(offset)
    )
    return {"items": list(items), "total": total or 0, "limit": limit, "offset": offset}


@router.get("/facets", response_model=Facets)
async def product_facets(session: SessionDep, filters: FiltersDep) -> Facets:
    """Filter sidebar data for the same query: brands, characteristics and price range,
    each with the number of products you'd get by picking that value."""
    if filters is None:
        return Facets(total=0, brands=[], specs=[], price={"min": None, "max": None}, on_sale=0)
    return await catalog.facets(session, filters)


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
    data = body.model_dump()
    await _validate_refs(session, data)
    product = Product(**data)
    session.add(product)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, SLUG_CONFLICT) from None
    # Re-read from the database: the in-memory object still holds the request's values
    # ("10", "12.5"), the column holds the normalized ones ("10.00", "12.50")
    product_id = product.id  # read before expiring: an expired attribute would lazy-load
    session.expire_all()
    return await _load(session, product_id)


@router.patch("/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: int, body: ProductUpdate, session: SessionDep, _: AdminUser
) -> Product:
    product = await _load(session, product_id)
    changes = body.changes()
    await _validate_refs(session, changes)

    # The "was" price must stay above the price, whichever of the two changes
    price = changes.get("price", product.price)
    old_price = changes.get("old_price", product.old_price)
    if old_price is not None and old_price <= price:
        raise HTTPException(422, "old_price must be greater than price")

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


@router.put("/{product_id}/images/order", response_model=list[ProductImageOut])
async def reorder_images(
    product_id: int, body: ImageOrder, session: SessionDep, _: AdminUser
) -> list[ProductImage]:
    """Set the gallery order. The first image is the main one (cards, cart, hero).
    The list must contain exactly the product's image ids."""
    product = await _load(session, product_id)
    current = {img.id: img for img in product.images}
    if sorted(body.image_ids) != sorted(current):
        raise HTTPException(422, "image_ids must list every image of the product exactly once")
    for position, image_id in enumerate(body.image_ids):
        current[image_id].position = position
    await session.commit()
    session.expire_all()
    return (await _load(session, product_id)).images
