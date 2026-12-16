from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, SessionDep, delete_snapshot
from app.schemas.catalog import (
    AuthorCreate,
    AuthorOut,
    AuthorPatch,
    AuthorSnapshot,
    CategoryCreate,
    CategoryOut,
    CategoryPatch,
    CategorySnapshot,
)
from app.schemas.common import PageLimit, PageOffset, PathId
from app.services import catalog

router = APIRouter(tags=["Catalog"])


@router.get("/authors", response_model=list[AuthorOut])
async def list_authors(
    session: SessionDep, offset: PageOffset = 0, limit: PageLimit = 20
) -> list[AuthorOut]:
    return await catalog.list_authors(session, offset, limit)


@router.post("/authors", response_model=AuthorOut, status_code=201)
async def create_author(
    data: AuthorCreate, session: SessionDep, user: CurrentUser
) -> AuthorOut:
    return await catalog.create_author(session, data)


@router.get("/authors/{author_id}", response_model=AuthorOut)
async def get_author(author_id: PathId, session: SessionDep) -> AuthorOut:
    author = await catalog.get_author(session, author_id)
    return (await catalog.authors_with_categories(session, [author]))[0]


@router.patch("/authors/{author_id}", response_model=AuthorOut)
async def update_author(
    author_id: PathId, data: AuthorPatch, session: SessionDep, user: CurrentUser
) -> AuthorOut:
    return await catalog.update_author(session, author_id, data)


@router.delete("/authors/{author_id}", status_code=204)
async def delete_author(
    author_id: PathId,
    session: SessionDep,
    user: CurrentUser,
    expected: AuthorSnapshot | None = None,
    if_unchanged: bool = False,
) -> Response:
    await catalog.delete_author(
        session, author_id, delete_snapshot(expected, if_unchanged)
    )
    return Response(status_code=204)


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(
    session: SessionDep, offset: PageOffset = 0, limit: PageLimit = 20
) -> list[CategoryOut]:
    records = await catalog.list_categories(session, offset, limit)
    return [CategoryOut.model_validate(category) for category in records]


@router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(
    data: CategoryCreate, session: SessionDep, user: CurrentUser
) -> CategoryOut:
    return CategoryOut.model_validate(await catalog.create_category(session, data))


@router.get("/categories/{category_id}", response_model=CategoryOut)
async def get_category(category_id: PathId, session: SessionDep) -> CategoryOut:
    return CategoryOut.model_validate(await catalog.get_category(session, category_id))


@router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: PathId, data: CategoryPatch, session: SessionDep, user: CurrentUser
) -> CategoryOut:
    record = await catalog.update_category(session, category_id, data)
    return CategoryOut.model_validate(record)


@router.delete("/categories/{category_id}", status_code=204)
async def delete_category(
    category_id: PathId,
    session: SessionDep,
    user: CurrentUser,
    expected: CategorySnapshot | None = None,
    if_unchanged: bool = False,
) -> Response:
    await catalog.delete_category(
        session, category_id, delete_snapshot(expected, if_unchanged)
    )
    return Response(status_code=204)
