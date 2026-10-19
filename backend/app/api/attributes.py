from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminUser, SessionDep
from app.models import Attribute, Product
from app.schemas.catalog import AttributeCreate, AttributeOut, AttributeUpdate

router = APIRouter(prefix="/attributes", tags=["attributes"])


@router.get("", response_model=list[AttributeOut])
async def list_attributes(session: SessionDep) -> list[Attribute]:
    """All product characteristics: names and units for the codes in Product.specs."""
    return list(
        await session.scalars(select(Attribute).order_by(Attribute.position, Attribute.name))
    )


@router.post("", response_model=AttributeOut, status_code=status.HTTP_201_CREATED)
async def create_attribute(body: AttributeCreate, session: SessionDep, _: AdminUser) -> Attribute:
    attribute = Attribute(**body.model_dump())
    session.add(attribute)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Attribute code already exists") from None
    return attribute


@router.patch("/{attribute_id}", response_model=AttributeOut)
async def update_attribute(
    attribute_id: int, body: AttributeUpdate, session: SessionDep, _: AdminUser
) -> Attribute:
    """The code itself is immutable: products store their values under it."""
    attribute = await session.get(Attribute, attribute_id)
    if attribute is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attribute not found")
    for field, value in body.changes().items():
        setattr(attribute, field, value)
    await session.commit()
    await session.refresh(attribute)
    return attribute


@router.delete("/{attribute_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_attribute(attribute_id: int, session: SessionDep, _: AdminUser) -> Response:
    attribute = await session.get(Attribute, attribute_id)
    if attribute is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attribute not found")
    in_use = await session.scalar(select(exists().where(Product.specs.has_key(attribute.code))))
    if in_use:
        raise HTTPException(status.HTTP_409_CONFLICT, "Some products still have this attribute")
    await session.delete(attribute)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
