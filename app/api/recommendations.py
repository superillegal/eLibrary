from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.schemas.common import PageLimit, PageOffset
from app.schemas.personal import RecommendationOut
from app.services.recommendations import recommend_books

router = APIRouter(prefix="/recommendations", tags=["Recommendations"])


@router.get("")
async def get_recommendations(
    session: SessionDep,
    user: CurrentUser,
    offset: PageOffset = 0,
    limit: PageLimit = 20,
) -> list[RecommendationOut]:
    return await recommend_books(session, user.id, offset, limit)
