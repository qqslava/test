from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, CurrentUser, OptionalUser, SessionDep
from app.models import Product, Review
from app.schemas.catalog import ReviewIn, ReviewOut
from app.schemas.common import Page
from app.services.reviews import recalculate_rating

router = APIRouter(tags=["reviews"])


def _author(review: Review) -> str:
    """Public display name: full name if set, otherwise a masked email ("ja***")."""
    if review.user.full_name:
        return review.user.full_name
    local = review.user.email.split("@", 1)[0]
    return f"{local[:2]}***"


def _out(review: Review, viewer_id: int | None) -> ReviewOut:
    return ReviewOut(
        id=review.id,
        rating=review.rating,
        text=review.text,
        author=_author(review),
        is_mine=review.user_id == viewer_id,
        created_at=review.created_at,
        updated_at=review.updated_at,
    )


async def _active_product(session: AsyncSession, slug: str, *, lock: bool = False) -> Product:
    stmt = select(Product).where(Product.slug == slug, Product.is_active.is_(True))
    if lock:
        # Serializes rating recalculation for this product: two reviews saved at the same
        # moment can't both compute the average from a stale state
        stmt = stmt.with_for_update()
    product = await session.scalar(stmt)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product


@router.get("/products/{slug}/reviews", response_model=Page[ReviewOut])
async def list_reviews(
    slug: str,
    session: SessionDep,
    user: OptionalUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    product = await _active_product(session, slug)
    total = await session.scalar(
        select(func.count()).select_from(Review).where(Review.product_id == product.id)
    )
    reviews = await session.scalars(
        select(Review)
        .where(Review.product_id == product.id)
        .options(selectinload(Review.user))
        .order_by(Review.created_at.desc(), Review.id.desc())
        .limit(limit)
        .offset(offset)
    )
    viewer = user.id if user else None
    return {
        "items": [_out(r, viewer) for r in reviews],
        "total": total or 0,
        "limit": limit,
        "offset": offset,
    }


@router.put("/products/{slug}/reviews/mine", response_model=ReviewOut)
async def upsert_my_review(
    slug: str, body: ReviewIn, user: CurrentUser, session: SessionDep, response: Response
) -> ReviewOut:
    """Create or replace your review of a product. 201 when created, 200 when updated."""
    product = await _active_product(session, slug, lock=True)
    review = await session.scalar(
        select(Review).where(Review.product_id == product.id, Review.user_id == user.id)
    )
    if review is None:
        review = Review(product_id=product.id, user_id=user.id)
        session.add(review)
        response.status_code = status.HTTP_201_CREATED
    review.rating = body.rating
    review.text = body.text.strip()

    await session.flush()
    await recalculate_rating(session, product)
    await session.commit()

    review = await session.scalar(
        select(Review).where(Review.id == review.id).options(selectinload(Review.user))
    )
    return _out(review, user.id)


@router.delete("/products/{slug}/reviews/mine", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_review(slug: str, user: CurrentUser, session: SessionDep) -> Response:
    product = await _active_product(session, slug, lock=True)
    review = await session.scalar(
        select(Review).where(Review.product_id == product.id, Review.user_id == user.id)
    )
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You haven't reviewed this product")
    await session.delete(review)
    await session.flush()
    await recalculate_rating(session, product)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/reviews/{review_id}", status_code=status.HTTP_204_NO_CONTENT)
async def moderate_review(review_id: int, session: SessionDep, _: AdminUser) -> Response:
    """Admin: remove an inappropriate review."""
    review = await session.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    product = await session.scalar(
        select(Product).where(Product.id == review.product_id).with_for_update()
    )
    await session.delete(review)
    await session.flush()
    await recalculate_rating(session, product)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
