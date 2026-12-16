from typing import Annotated, Self

from pydantic import Field, model_validator

from app.schemas.common import InputModel, OutputModel


Rating = Annotated[int, Field(strict=True, ge=1, le=5)]
ReviewText = Annotated[str, Field(min_length=1, max_length=5000)]


class ReviewWrite(InputModel):
    rating: Rating
    text: ReviewText


class ReviewPatch(InputModel):
    expected: ReviewWrite
    rating: Rating | None = None
    text: ReviewText | None = None

    @model_validator(mode="after")
    def check_changes(self) -> Self:
        fields = self.model_fields_set - {"expected"}
        if not fields or any(getattr(self, name) is None for name in fields):
            raise ValueError("Provide at least one non-null review field to update")
        return self


class ReviewOut(OutputModel):
    id: int
    user_id: int
    book_id: int
    rating: int
    text: str
