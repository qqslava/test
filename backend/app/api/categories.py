from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, SessionDep
from app.models import Category, Product
from app.schemas.catalog import CategoryCreate, CategoryOut, CategoryUpdate

router = APIRouter(prefix="/categories", tags=["categories"])

CONFLICT = "Category with this name or slug already exists"


async def _get_or_404(session: SessionDep, category_id: int) -> Category:
    category = await session.get(Category, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    return category


@router.get("", response_model=list[CategoryOut])
async def list_categories(session: SessionDep) -> list[Category]:
    return list(await session.scalars(select(Category).order_by(Category.name)))


@router.get("/{slug}", response_model=CategoryOut)
async def get_category(slug: str, session: SessionDep) -> Category:
    category = await session.scalar(select(Category).where(Category.slug == slug))
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    return category


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(body: CategoryCreate, session: SessionDep, _: AdminUser) -> Category:
    category = Category(**body.model_dump())
    session.add(category)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, CONFLICT) from None
    return category


@router.patch("/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: int, body: CategoryUpdate, session: SessionDep, _: AdminUser
) -> Category:
    category = await _get_or_404(session, category_id)
    for field, value in body.changes().items():
        setattr(category, field, value)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, CONFLICT) from None
    await session.refresh(category)
    return category


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(category_id: int, session: SessionDep, _: AdminUser) -> Response:
    category = await _get_or_404(session, category_id)
    has_products = await session.scalar(select(exists().where(Product.category_id == category_id)))
    if has_products:
        raise HTTPException(status.HTTP_409_CONFLICT, "Category still has products")
    await session.delete(category)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
