from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, SessionDep
from app.models import Brand, Product
from app.schemas.catalog import BrandCreate, BrandOut, BrandUpdate

router = APIRouter(prefix="/brands", tags=["brands"])

CONFLICT = "Brand with this name or slug already exists"


@router.get("", response_model=list[BrandOut])
async def list_brands(session: SessionDep) -> list[Brand]:
    return list(await session.scalars(select(Brand).order_by(Brand.name)))


@router.post("", response_model=BrandOut, status_code=status.HTTP_201_CREATED)
async def create_brand(body: BrandCreate, session: SessionDep, _: AdminUser) -> Brand:
    brand = Brand(**body.model_dump())
    session.add(brand)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, CONFLICT) from None
    return brand


@router.patch("/{brand_id}", response_model=BrandOut)
async def update_brand(
    brand_id: int, body: BrandUpdate, session: SessionDep, _: AdminUser
) -> Brand:
    brand = await session.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    for field, value in body.changes().items():
        setattr(brand, field, value)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, CONFLICT) from None
    await session.refresh(brand)
    return brand


@router.delete("/{brand_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_brand(brand_id: int, session: SessionDep, _: AdminUser) -> Response:
    brand = await session.get(Brand, brand_id)
    if brand is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Brand not found")
    if await session.scalar(select(exists().where(Product.brand_id == brand_id))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Brand still has products")
    await session.delete(brand)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
