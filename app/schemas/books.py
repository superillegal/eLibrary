from typing import Annotated

from pydantic import Field

from app.schemas.catalog import CatalogPatch, Year
from app.schemas.common import InputModel, OutputModel, ResourceId
from app.schemas.reviews import ReviewOut

Title = Annotated[str, Field(min_length=1, max_length=250)]
Description = Annotated[str, Field(min_length=1, max_length=10000)]


class BookCreate(InputModel):
    title: Title
    description: Description
    publication_year: Year
    author_id: ResourceId
    category_id: ResourceId


class BookSnapshot(BookCreate, str_strip_whitespace=False):
    pass


class BookFields(CatalogPatch):
    title: Title | None = None
    description: Description | None = None
    publication_year: Year | None = None
    author_id: ResourceId | None = None
    category_id: ResourceId | None = None


class BookPatch(BookFields, str_strip_whitespace=True):
    expected: BookFields | None = None


class BookOut(OutputModel):
    id: int
    title: str
    description: str
    publication_year: int
    author_id: int
    category_id: int
    open_library_id: str | None = None
    cover_url: str | None = None


class BookWithRating(BookOut):
    average_rating: float | None


class BookDetail(BookWithRating):
    reviews: list[ReviewOut]
