from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.schemas.common import PageLimit, PageOffset, PathId
from app.schemas.reviews import ReviewOut, ReviewPatch, ReviewWrite
from app.services import reviews

router = APIRouter(prefix="/books", tags=["Reviews"])


@router.post("/{book_id}/review", status_code=201)
async def create_review(
    book_id: PathId, data: ReviewWrite, session: SessionDep, user: CurrentUser
) -> ReviewOut:
    return await reviews.write_review(session, user.id, book_id, data, create_only=True)


@router.put("/{book_id}/review")
async def write_review(
    book_id: PathId, data: ReviewWrite, session: SessionDep, user: CurrentUser
) -> ReviewOut:
    return await reviews.write_review(session, user.id, book_id, data)


@router.patch("/{book_id}/review")
async def edit_review(
    book_id: PathId, data: ReviewPatch, session: SessionDep, user: CurrentUser
) -> ReviewOut:
    return await reviews.edit_review(session, user.id, book_id, data)


@router.get("/{book_id}/reviews")
async def list_reviews(
    book_id: PathId,
    session: SessionDep,
    offset: PageOffset = 0,
    limit: PageLimit = 20,
) -> list[ReviewOut]:
    return await reviews.list_reviews(session, book_id, offset, limit)
