from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, SessionDep
from app.models import ReadingStatus
from app.schemas.common import FilterId, PageLimit, PageOffset, PathId
from app.schemas.personal import FavoriteCreate, FavoriteOut, FavoriteUpdate
from app.services import favorites

router = APIRouter(prefix="/favorites", tags=["Favorites"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_favorite(
    data: FavoriteCreate, session: SessionDep, user: CurrentUser
) -> FavoriteOut:
    return await favorites.add_favorite(session, user.id, data.book_id)


@router.get("")
async def list_favorites(
    session: SessionDep,
    user: CurrentUser,
    reading_status: ReadingStatus | None = None,
    book_id: FilterId = None,
    offset: PageOffset = 0,
    limit: PageLimit = 20,
) -> list[FavoriteOut]:
    return await favorites.list_favorites(
        session, user.id, reading_status, offset, limit, book_id=book_id
    )


@router.patch("/{favorite_id}")
async def update_favorite(
    favorite_id: PathId, data: FavoriteUpdate, session: SessionDep, user: CurrentUser
) -> FavoriteOut:
    return await favorites.update_favorite(
        session, user.id, favorite_id, data.reading_status
    )


@router.delete("/{favorite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_favorite(
    favorite_id: PathId, session: SessionDep, user: CurrentUser
) -> Response:
    await favorites.delete_favorite(session, user.id, favorite_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
