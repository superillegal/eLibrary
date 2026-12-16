from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import CurrentUser, SessionDep, delete_snapshot
from app.schemas.books import (
    BookCreate,
    BookDetail,
    BookOut,
    BookPatch,
    BookSnapshot,
    BookWithRating,
)
from app.schemas.common import FilterId, PageLimit, PageOffset, PathId
from app.services import books

router = APIRouter(prefix="/books", tags=["Books"])


@router.get("", response_model=list[BookWithRating])
async def list_books(
    session: SessionDep,
    search: Annotated[str | None, Query(min_length=1, max_length=250)] = None,
    author_id: FilterId = None,
    category_id: FilterId = None,
    publication_year: Annotated[int | None, Query(ge=1, le=9999)] = None,
    offset: PageOffset = 0,
    limit: PageLimit = 20,
) -> list[BookWithRating]:
    return await books.list_books(
        session, search, author_id, category_id, publication_year, offset, limit
    )


@router.post("", response_model=BookOut, status_code=201)
async def create_book(
    data: BookCreate, session: SessionDep, user: CurrentUser
) -> BookOut:
    return BookOut.model_validate(await books.create_book(session, data))


@router.get("/{book_id}", response_model=BookDetail)
async def get_book(book_id: PathId, session: SessionDep) -> BookDetail:
    return await books.get_book_detail(session, book_id)


@router.patch("/{book_id}", response_model=BookOut)
async def update_book(
    book_id: PathId, data: BookPatch, session: SessionDep, user: CurrentUser
) -> BookOut:
    return BookOut.model_validate(await books.update_book(session, book_id, data))


@router.delete("/{book_id}", status_code=204)
async def delete_book(
    book_id: PathId,
    session: SessionDep,
    user: CurrentUser,
    expected: BookSnapshot | None = None,
    if_unchanged: bool = False,
) -> Response:
    await books.delete_book(session, book_id, delete_snapshot(expected, if_unchanged))
    return Response(status_code=204)
