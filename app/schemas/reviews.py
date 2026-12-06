from pydantic import Field

from app.schemas.common import InputModel, OutputModel


class ReviewWrite(InputModel):
    rating: int = Field(strict=True, ge=1, le=5)
    text: str = Field(min_length=1, max_length=5000)


class ReviewOut(OutputModel):
    id: int
    user_id: int
    book_id: int
    rating: int
    text: str
