from app.models import ReadingStatus
from app.schemas.books import BookOut
from app.schemas.common import InputModel, OutputModel, ResourceId


class FavoriteCreate(InputModel):
    book_id: ResourceId


class FavoriteUpdate(InputModel):
    reading_status: ReadingStatus


class FavoriteOut(OutputModel):
    id: int
    user_id: int
    book_id: int
    reading_status: ReadingStatus
    book: BookOut


class RecommendationOut(BookOut):
    author_name: str
    score: int
    relevance: float
    reasons: list[str]
