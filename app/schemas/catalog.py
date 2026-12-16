from typing import Annotated, Self

from pydantic import Field, model_validator

from app.schemas.common import InputModel, OutputModel

Year = Annotated[int, Field(strict=True, ge=1, le=9999)]
AuthorName = Annotated[str, Field(min_length=1, max_length=200)]
CategoryName = Annotated[str, Field(min_length=1, max_length=100)]


class CatalogPatch(InputModel, str_strip_whitespace=False):
    # Original values come directly from storage, including historical whitespace.
    @model_validator(mode="after")
    def check_fields(self) -> Self:
        changed = self.model_fields_set - {"expected"}
        if not changed:
            raise ValueError("Provide at least one field to update")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Catalog fields cannot be null")
        expected = getattr(self, "expected", None)
        if expected is not None and expected.model_fields_set != changed:
            raise ValueError("Expected values must match the fields being updated")
        return self


class CategoryCreate(InputModel):
    name: CategoryName


class CategorySnapshot(CategoryCreate, str_strip_whitespace=False):
    pass


class CategoryFields(CatalogPatch):
    name: CategoryName | None = None


class CategoryPatch(CategoryFields, str_strip_whitespace=True):
    expected: CategoryFields | None = None


class CategoryOut(OutputModel):
    id: int
    name: str


class AuthorCreate(InputModel):
    full_name: AuthorName
    birth_year: Year


class AuthorSnapshot(AuthorCreate, str_strip_whitespace=False):
    pass


class AuthorFields(CatalogPatch):
    full_name: AuthorName | None = None
    birth_year: Year | None = None


class AuthorPatch(AuthorFields, str_strip_whitespace=True):
    expected: AuthorFields | None = None


class AuthorOut(OutputModel):
    id: int
    full_name: str
    birth_year: int
    categories: list[CategoryOut]
