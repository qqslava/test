from decimal import Decimal

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentUser, RedisDep, SessionDep
from app.config import get_settings
from app.models import Product
from app.schemas.cart import CartItemSet, CartLine, CartOut, CartProduct
from app.services.cart import Cart

router = APIRouter(prefix="/cart", tags=["cart"])


async def build_cart_view(session: SessionDep, cart: Cart) -> CartOut:
    items = await cart.items()
    products = {
        p.id: p
        for p in await session.scalars(
            select(Product)
            .where(Product.id.in_(items.keys()))
            .options(selectinload(Product.images))
        )
    }

    lines: list[CartLine] = []
    total = Decimal("0.00")  # money always has two decimals, even when it's zero
    for product_id, quantity in sorted(items.items()):
        product = products.get(product_id)
        if product is None or not product.is_active:
            lines.append(
                CartLine(
                    product=None,
                    product_id=product_id,
                    quantity=quantity,
                    line_total=Decimal("0.00"),
                    issue="unavailable",
                )
            )
            continue

        line_total = product.price * quantity
        issue = "insufficient_stock" if quantity > product.stock else None
        if issue is None:
            total += line_total
        lines.append(
            CartLine(
                product=CartProduct(
                    id=product.id,
                    name=product.name,
                    slug=product.slug,
                    price=product.price,
                    stock=product.stock,
                    image_url=product.images[0].url if product.images else None,
                ),
                product_id=product_id,
                quantity=quantity,
                line_total=line_total,
                issue=issue,
            )
        )

    return CartOut(
        items=lines,
        total=total,
        items_count=sum(line.quantity for line in lines),
        can_checkout=bool(lines) and all(line.issue is None for line in lines),
    )


@router.get("", response_model=CartOut)
async def get_cart(user: CurrentUser, session: SessionDep, redis: RedisDep) -> CartOut:
    return await build_cart_view(session, Cart(redis, user.id))


@router.put("/items/{product_id}", response_model=CartOut)
async def set_item(
    product_id: int, body: CartItemSet, user: CurrentUser, session: SessionDep, redis: RedisDep
) -> CartOut:
    """Set the quantity of a product in the cart (adds it if missing)."""
    max_qty = get_settings().cart_max_quantity
    if body.quantity > max_qty:
        raise HTTPException(422, f"Quantity cannot exceed {max_qty}")

    product = await session.get(Product, product_id)
    if product is None or not product.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    if body.quantity > product.stock:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Only {product.stock} left in stock")

    cart = Cart(redis, user.id)
    await cart.set(product_id, body.quantity)
    return await build_cart_view(session, cart)


@router.delete("/items/{product_id}", response_model=CartOut)
async def remove_item(
    product_id: int, user: CurrentUser, session: SessionDep, redis: RedisDep
) -> CartOut:
    cart = Cart(redis, user.id)
    await cart.remove(product_id)
    return await build_cart_view(session, cart)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def clear_cart(user: CurrentUser, redis: RedisDep) -> Response:
    await Cart(redis, user.id).clear()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
