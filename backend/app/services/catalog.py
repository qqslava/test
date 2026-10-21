"""Catalog queries: category tree helpers, product filters and facets.

How facet counts work (the "Brand: ASUS (12)" numbers in the sidebar)
--------------------------------------------------------------------
Each facet is counted with every active filter applied EXCEPT its own. So when you
tick "ASUS", the brand list still shows how many Lenovo laptops you'd get by ticking
Lenovo too, while the RAM facet already reflects only ASUS laptops. Without this
"exclude own filter" rule, ticking one brand would hide all the other brands.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Attribute, Brand, Category, Product
from app.schemas.catalog import (
    CategoryNode,
    CategoryOut,
    CategoryRef,
    Facets,
    FacetValue,
    PriceRange,
    SpecFacet,
)

# --- Category tree ---


def subtree_ids(category_id: int) -> Select:
    """SELECT of the category's id plus all its descendants' ids (recursive CTE)."""
    tree = (
        select(Category.id)
        .where(Category.id == category_id)
        .cte("category_subtree", recursive=True)
    )
    tree = tree.union_all(select(Category.id).where(Category.parent_id == tree.c.id))
    return select(tree.c.id)


async def all_categories(session: AsyncSession) -> list[Category]:
    # A small shop has dozens of categories, not thousands: loading them all and
    # walking the tree in Python is simpler than SQL for breadcrumbs and menus.
    return list(await session.scalars(select(Category).order_by(Category.position, Category.name)))


def breadcrumbs(category: Category, by_id: dict[int, Category]) -> list[CategoryRef]:
    path: list[CategoryRef] = []
    current = by_id.get(category.parent_id) if category.parent_id else None
    while current is not None:
        path.append(CategoryRef.model_validate(current))
        current = by_id.get(current.parent_id) if current.parent_id else None
    return list(reversed(path))


def is_descendant(candidate_id: int, ancestor_id: int, by_id: dict[int, Category]) -> bool:
    """True if `candidate_id` is `ancestor_id` itself or somewhere below it."""
    current = by_id.get(candidate_id)
    while current is not None:
        if current.id == ancestor_id:
            return True
        current = by_id.get(current.parent_id) if current.parent_id else None
    return False


async def category_tree(session: AsyncSession) -> list[CategoryNode]:
    categories = await all_categories(session)
    direct_counts = dict(
        (
            await session.execute(
                select(Product.category_id, func.count())
                .where(Product.is_active.is_(True))
                .group_by(Product.category_id)
            )
        ).all()
    )

    children: dict[int | None, list[Category]] = {}
    for c in categories:
        children.setdefault(c.parent_id, []).append(c)

    def build(category: Category) -> CategoryNode:
        kids = [build(child) for child in children.get(category.id, [])]
        return CategoryNode(
            **CategoryOut.model_validate(category).model_dump(),
            product_count=direct_counts.get(category.id, 0) + sum(k.product_count for k in kids),
            children=kids,
        )

    return [build(root) for root in children.get(None, [])]


# --- Product filters ---


@dataclass
class ProductFilters:
    q: str | None = None
    category_id: int | None = None  # includes subcategories
    brands: list[str] = field(default_factory=list)  # brand slugs
    specs: dict[str, list[str]] = field(default_factory=dict)  # code -> accepted values
    min_price: Decimal | None = None
    max_price: Decimal | None = None
    in_stock: bool | None = None
    max_stock: int | None = None
    on_sale: bool = False
    visibility: str = "active"  # active | hidden | all

    def conditions(self, exclude: str | None = None) -> list:
        """SQL conditions for these filters. `exclude` skips one filter: "brand",
        "price", "on_sale" or "spec:<code>" — that's how facets ignore their own filter."""
        conds = []
        if self.visibility == "active":
            conds.append(Product.is_active.is_(True))
        elif self.visibility == "hidden":
            conds.append(Product.is_active.is_(False))
        if self.q:
            pattern = f"%{_escape_like(self.q.strip())}%"
            conds.append(
                or_(
                    Product.name.ilike(pattern, escape="\\"),
                    Product.slug.ilike(pattern, escape="\\"),
                    Product.description.ilike(pattern, escape="\\"),
                    Product.brand.has(Brand.name.ilike(pattern, escape="\\")),
                )
            )
        if self.category_id is not None:
            conds.append(Product.category_id.in_(subtree_ids(self.category_id)))
        if self.brands and exclude != "brand":
            conds.append(Product.brand.has(Brand.slug.in_(self.brands)))
        for code, values in self.specs.items():
            if values and exclude != f"spec:{code}":
                conds.append(Product.specs[code].astext.in_(values))
        if exclude != "price":
            if self.min_price is not None:
                conds.append(Product.price >= self.min_price)
            if self.max_price is not None:
                conds.append(Product.price <= self.max_price)
        if self.in_stock is True:
            conds.append(Product.stock > 0)
        elif self.in_stock is False:
            conds.append(Product.stock == 0)
        if self.max_stock is not None:
            conds.append(Product.stock <= self.max_stock)
        if self.on_sale and exclude != "on_sale":
            conds.append(Product.old_price.is_not(None))
        return conds


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _sort_values(values: list[FacetValue]) -> list[FacetValue]:
    """Numbers in numeric order (4, 8, 16, 32), everything else alphabetically."""

    def key(v: FacetValue):
        try:
            return (0, float(v.value), "")
        except ValueError:
            return (1, 0.0, v.value.lower())

    return sorted(values, key=key)


def _label(value: str) -> str:
    # JSON booleans come back from ->> as 'true'/'false'
    return {"true": "Так", "false": "Ні"}.get(value, value)


async def facets(session: AsyncSession, filters: ProductFilters) -> Facets:
    total = await session.scalar(
        select(func.count()).select_from(Product).where(*filters.conditions())
    )

    brand_rows = await session.execute(
        select(Brand.slug, Brand.name, func.count(Product.id))
        .join(Product, Product.brand_id == Brand.id)
        .where(*filters.conditions(exclude="brand"))
        .group_by(Brand.slug, Brand.name)
        .order_by(Brand.name)
    )
    brands = [FacetValue(value=slug, label=name, count=n) for slug, name, n in brand_rows]

    spec_facets: list[SpecFacet] = []
    attributes = await session.scalars(
        select(Attribute).where(Attribute.filterable.is_(True)).order_by(Attribute.position)
    )
    for attr in attributes:
        value = Product.specs[attr.code].astext
        rows = await session.execute(
            select(value, func.count())
            .where(*filters.conditions(exclude=f"spec:{attr.code}"))
            .where(Product.specs.has_key(attr.code))
            .group_by(value)
        )
        values = [FacetValue(value=v, label=_label(v), count=n) for v, n in rows]
        if values:
            spec_facets.append(
                SpecFacet(
                    code=attr.code, name=attr.name, unit=attr.unit, values=_sort_values(values)
                )
            )

    low, high = (
        await session.execute(
            select(func.min(Product.price), func.max(Product.price)).where(
                *filters.conditions(exclude="price")
            )
        )
    ).one()
    on_sale = await session.scalar(
        select(func.count())
        .select_from(Product)
        .where(*filters.conditions(exclude="on_sale"))
        .where(Product.old_price.is_not(None))
    )

    return Facets(
        total=total or 0,
        brands=brands,
        specs=spec_facets,
        price=PriceRange(min=low, max=high),
        on_sale=on_sale or 0,
    )
