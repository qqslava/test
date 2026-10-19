from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, SessionDep
from app.models import Category, Product
from app.schemas.catalog import (
    CategoryCreate,
    CategoryDetail,
    CategoryNode,
    CategoryOut,
    CategoryUpdate,
)
from app.services import catalog

router = APIRouter(prefix="/categories", tags=["categories"])

CONFLICT = "Category with this name or slug already exists"


async def _get_or_404(session: SessionDep, category_id: int) -> Category:
    category = await session.get(Category, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    return category


async def _ensure_parent(session: SessionDep, parent_id: int | None) -> None:
    if parent_id is not None and await session.get(Category, parent_id) is None:
        raise HTTPException(422, "Parent category does not exist")


@router.get("", response_model=list[CategoryOut])
async def list_categories(session: SessionDep) -> list[Category]:
    """Flat list of every category (use parent_id to rebuild the tree)."""
    return await catalog.all_categories(session)


@router.get("/tree", response_model=list[CategoryNode])
async def category_tree(session: SessionDep) -> list[CategoryNode]:
    """Nested tree for menus, with active product counts per branch."""
    return await catalog.category_tree(session)


@router.get("/{slug}", response_model=CategoryDetail)
async def get_category(slug: str, session: SessionDep) -> CategoryDetail:
    categories = await catalog.all_categories(session)
    by_id = {c.id: c for c in categories}
    category = next((c for c in categories if c.slug == slug), None)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    return CategoryDetail(
        **CategoryOut.model_validate(category).model_dump(),
        breadcrumbs=catalog.breadcrumbs(category, by_id),
        children=[CategoryOut.model_validate(c) for c in categories if c.parent_id == category.id],
    )


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(body: CategoryCreate, session: SessionDep, _: AdminUser) -> Category:
    await _ensure_parent(session, body.parent_id)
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
    changes = body.changes()

    if changes.get("parent_id") is not None:
        await _ensure_parent(session, changes["parent_id"])
        by_id = {c.id: c for c in await catalog.all_categories(session)}
        # Moving a category under itself or its own descendant would detach a loop
        # from the tree: it would vanish from every menu
        if catalog.is_descendant(changes["parent_id"], category.id, by_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "A category can't be moved inside itself")

    for field, value in changes.items():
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
    if await session.scalar(select(exists().where(Category.parent_id == category_id))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Category still has subcategories")
    if await session.scalar(select(exists().where(Product.category_id == category_id))):
        raise HTTPException(status.HTTP_409_CONFLICT, "Category still has products")
    await session.delete(category)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
