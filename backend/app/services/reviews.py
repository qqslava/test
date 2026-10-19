from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Product, Review


async def recalculate_rating(session: AsyncSession, product: Product) -> None:
    """Refresh the product's denormalized rating from its reviews.

    Call it in the same transaction that changed the reviews, after locking the
    product row (SELECT ... FOR UPDATE), so concurrent writers can't interleave.
    """
    avg, count = (
        await session.execute(
            select(func.coalesce(func.avg(Review.rating), 0), func.count(Review.id)).where(
                Review.product_id == product.id
            )
        )
    ).one()
    product.rating_avg = round(avg, 2)
    product.rating_count = count
