from typing import Annotated, ClassVar, Self

from pydantic import BaseModel, StringConstraints, model_validator

# Lowercase latin words separated by single dashes: "gaming-laptops"
Slug = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    ),
]


class PatchModel(BaseModel):
    """Base for PATCH bodies: omitted field = keep as is, explicit null = 422.

    None defaults only mean "not sent". Fields listed in `nullable_fields` are the
    exception: for them an explicit null is a real value (e.g. "remove the brand").
    """

    nullable_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _forbid_explicit_nulls(self) -> Self:
        nulls = [
            f
            for f in self.model_fields_set
            if getattr(self, f) is None and f not in self.nullable_fields
        ]
        if nulls:
            raise ValueError(f"fields cannot be null: {', '.join(sorted(nulls))}")
        return self

    def changes(self) -> dict:
        return self.model_dump(exclude_unset=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
