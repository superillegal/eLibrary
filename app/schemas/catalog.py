from typing import Annotated, Self

from pydantic import Field, model_validator

from app.schemas.common import InputModel, OutputModel

Year = Annotated[int, Field(strict=True, ge=1, le=9999)]
AuthorName = Annotated[str, Field(min_length=1, max_length=200)]
CategoryName = Annotated[str, Field(min_length=1, max_length=100)]


class CatalogPatch(InputModel):
    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Catalog fields cannot be null")
        return self


class CategoryCreate(InputModel):
    name: CategoryName


class CategoryPatch(CatalogPatch):
    name: CategoryName | None = None


class CategoryOut(OutputModel):
    id: int
    name: str


class AuthorCreate(InputModel):
    full_name: AuthorName
    birth_year: Year


class AuthorPatch(CatalogPatch):
    full_name: AuthorName | None = None
    birth_year: Year | None = None


class AuthorOut(OutputModel):
    id: int
    full_name: str
    birth_year: int
    categories: list[CategoryOut]
