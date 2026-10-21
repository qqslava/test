"""Bulk product import/export as CSV (opens in Excel and Google Sheets).

Columns: slug, name, category, brand, price, old_price, stock, is_active, description,
then one `spec.<code>` column per characteristic. Category and brand are slugs.

Import rules:
- rows are matched by slug: an existing slug is updated, a new one is created
- only the columns present in the file are changed; for a new product name, category
  and price are required
- if the file has any spec.* columns, they replace the product's characteristics
  (an empty cell removes that characteristic)
- all or nothing: if any row has an error, nothing is written
"""

import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Attribute, Brand, Category, Product
from app.schemas.catalog import ProductCreate, ProductUpdate

BASE_COLUMNS = [
    "slug",
    "name",
    "category",
    "brand",
    "price",
    "old_price",
    "stock",
    "is_active",
    "description",
]
SPEC_PREFIX = "spec."
MAX_ROWS = 5000
TRUE = {"true", "1", "yes", "так"}
FALSE = {"false", "0", "no", "ні"}


# --- Export ---


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


async def export_csv(session: AsyncSession, delimiter: str = ",") -> str:
    attributes = list(
        await session.scalars(select(Attribute).order_by(Attribute.position, Attribute.code))
    )
    products = await session.scalars(
        select(Product)
        .options(selectinload(Product.category), selectinload(Product.brand))
        .order_by(Product.id)
    )
    out = io.StringIO()
    # BOM: without it Excel opens UTF-8 Cyrillic as mojibake
    out.write("﻿")
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\n")
    writer.writerow(BASE_COLUMNS + [SPEC_PREFIX + a.code for a in attributes])
    for p in products:
        writer.writerow(
            [
                p.slug,
                p.name,
                p.category.slug,
                p.brand.slug if p.brand else "",
                _cell(p.price),
                _cell(p.old_price),
                p.stock,
                _cell(p.is_active),
                p.description,
            ]
            + [_cell(p.specs.get(a.code)) for a in attributes]
        )
    return out.getvalue()


# --- Import ---


@dataclass
class RowError:
    row: int
    slug: str | None
    message: str


@dataclass
class ImportResult:
    rows: int = 0
    created: int = 0
    updated: int = 0
    errors: list[RowError] = field(default_factory=list)


def _spec_value(raw: str) -> str | int | float | bool:
    """CSV has no types: "true" → bool, "16" → int, "15.6" → float, else text."""
    low = raw.lower()
    if low in ("true", "false"):
        return low == "true"
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw.replace(",", "."))
    except ValueError:
        return raw


def _bool(raw: str) -> bool:
    low = raw.strip().lower()
    if low in TRUE:
        return True
    if low in FALSE:
        return False
    raise ValueError(f"is_active must be true or false, got {raw!r}")


def _decimal(raw: str, column: str) -> Decimal | None:
    raw = raw.strip().replace(" ", "").replace(",", ".")
    if not raw:
        return None
    try:
        return Decimal(raw)
    except ArithmeticError:
        raise ValueError(f"{column} is not a number: {raw!r}") from None


def _pydantic_message(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(x) for x in e['loc']) or 'row'}: {e['msg']}" for e in exc.errors()
    )


def read_rows(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = content.decode("utf-8-sig")  # Excel adds a BOM
    first_line = text.split("\n", 1)[0]
    # Excel with a Ukrainian locale saves with ";"
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    header = [h.strip() for h in (reader.fieldnames or [])]
    reader.fieldnames = header
    return header, list(reader)


async def import_csv(session: AsyncSession, content: bytes, *, apply: bool) -> ImportResult:
    result = ImportResult()
    try:
        header, rows = read_rows(content)
    except UnicodeDecodeError:
        result.errors.append(RowError(1, None, "File must be UTF-8 encoded CSV"))
        return result

    if "slug" not in header:
        result.errors.append(RowError(1, None, "Missing required column: slug"))
        return result
    known = set(BASE_COLUMNS)
    spec_columns = [h for h in header if h.startswith(SPEC_PREFIX)]
    unknown_columns = [h for h in header if h not in known and h not in spec_columns and h]
    if unknown_columns:
        result.errors.append(RowError(1, None, f"Unknown columns: {', '.join(unknown_columns)}"))
    if len(rows) > MAX_ROWS:
        result.errors.append(RowError(1, None, f"At most {MAX_ROWS} rows per file"))
    if result.errors:
        return result

    attribute_codes = set(await session.scalars(select(Attribute.code)))
    unknown_specs = sorted(
        c[len(SPEC_PREFIX) :] for c in spec_columns if c[len(SPEC_PREFIX) :] not in attribute_codes
    )
    if unknown_specs:
        result.errors.append(
            RowError(1, None, f"Unknown characteristics: {', '.join(unknown_specs)}")
        )
        return result

    categories = {c.slug: c.id for c in await session.scalars(select(Category))}
    brands = {b.slug: b.id for b in await session.scalars(select(Brand))}
    slugs = [r.get("slug", "").strip() for r in rows]
    existing = {
        p.slug: p for p in await session.scalars(select(Product).where(Product.slug.in_(slugs)))
    }

    seen: set[str] = set()
    for line, row in enumerate(rows, start=2):
        result.rows += 1
        slug = (row.get("slug") or "").strip()
        data = _parse_row(line, slug, row, header, spec_columns, categories, brands, seen)
        if isinstance(data, RowError):
            result.errors.append(data)
            continue
        seen.add(slug)

        product = existing.get(slug)
        try:
            if product is None:
                validated = ProductCreate(**data).model_dump()
                result.created += 1
                if apply:
                    session.add(Product(**validated))
            else:
                data.pop("slug")
                changes = ProductUpdate(**data).changes()
                price = changes.get("price", product.price)
                old_price = changes.get("old_price", product.old_price)
                if old_price is not None and old_price <= price:
                    raise ValueError("old_price must be greater than price")
                result.updated += 1
                if apply:
                    for name, value in changes.items():
                        setattr(product, name, value)
        except ValidationError as exc:
            result.errors.append(RowError(line, slug, _pydantic_message(exc)))
        except ValueError as exc:
            result.errors.append(RowError(line, slug, str(exc)))

    if result.errors:
        result.created = result.updated = 0
    return result


def _parse_row(line, slug, row, header, spec_columns, categories, brands, seen):
    """Parse one row into ProductCreate/Update kwargs, or return a RowError."""
    if not slug:
        return RowError(line, None, "slug is empty")
    if slug in seen:
        return RowError(line, slug, "duplicate slug in the file")
    data: dict = {"slug": slug}
    try:
        for column in ("name", "description"):
            if column in header:
                data[column] = row.get(column) or ""
        if "name" in data and not data["name"].strip():
            del data["name"]  # empty name = keep / required check below for new rows
        if "category" in header:
            value = (row.get("category") or "").strip()
            if value:
                if value not in categories:
                    raise ValueError(f"unknown category {value!r}")
                data["category_id"] = categories[value]
        if "brand" in header:
            value = (row.get("brand") or "").strip()
            if value and value not in brands:
                raise ValueError(f"unknown brand {value!r}")
            data["brand_id"] = brands[value] if value else None
        if "price" in header:
            price = _decimal(row.get("price") or "", "price")
            if price is not None:
                data["price"] = price
        if "old_price" in header:
            data["old_price"] = _decimal(row.get("old_price") or "", "old_price")
        if "stock" in header and (row.get("stock") or "").strip():
            raw = row["stock"].strip()
            if not raw.isdigit():
                raise ValueError(f"stock must be a whole number, got {raw!r}")
            data["stock"] = int(raw)
        if "is_active" in header and (row.get("is_active") or "").strip():
            data["is_active"] = _bool(row["is_active"])
        if spec_columns:
            data["specs"] = {
                c[len(SPEC_PREFIX) :]: _spec_value(row[c].strip())
                for c in spec_columns
                if (row.get(c) or "").strip()
            }
    except ValueError as exc:
        return RowError(line, slug, str(exc))
    return data
