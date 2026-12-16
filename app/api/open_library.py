from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request

from app.api.deps import CurrentUser, SessionDep
from app.models import Book
from app.schemas.books import BookOut
from app.schemas.open_library import WORK_ID_PATTERN, SearchPage
from app.services.book_import import import_work, link_local_books
from app.services.open_library import OpenLibrary

router = APIRouter(prefix="/open-library", tags=["Open Library"])


async def get_open_library(request: Request) -> OpenLibrary:
    return request.app.state.open_library


LibraryDep = Annotated[OpenLibrary, Depends(get_open_library)]
SearchTerm = Annotated[str | None, Query(min_length=1, max_length=250)]


@router.get("/search", response_model=SearchPage)
async def search_open_library(
    library: LibraryDep,
    session: SessionDep,
    title: SearchTerm = None,
    author: SearchTerm = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SearchPage:
    title = (title or "").strip() or None
    author = (author or "").strip() or None
    if not (title or author):
        raise HTTPException(422, "Укажите название книги или автора.")
    results = await library.search(title=title, author=author, page=page, limit=limit)
    await link_local_books(session, results.items)
    return results


@router.post("/import/{work_id}", response_model=BookOut, status_code=201)
async def import_open_library_book(
    work_id: Annotated[str, Path(pattern=WORK_ID_PATTERN)],
    session: SessionDep,
    library: LibraryDep,
    user: CurrentUser,
) -> Book:
    return await import_work(session, library, work_id)
