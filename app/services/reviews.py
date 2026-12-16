from fastapi import HTTPException
from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import ScalarSelect

from app.models import Book, Review
from app.schemas.reviews import ReviewOut, ReviewPatch, ReviewWrite


def next_review_order(user_id: int) -> ScalarSelect[int]:
    # SQLite serializes writes. Allocating the next order inside the statement
    # keeps edits to different editions in the same order as their commits.
    return (
        select(func.coalesce(func.max(Review.updated_order), 0) + 1)
        .where(Review.user_id == user_id)
        .scalar_subquery()
    )


async def write_review(
    session: AsyncSession,
    user_id: int,
    book_id: int,
    data: ReviewWrite,
    *,
    create_only: bool = False,
) -> ReviewOut:
    statement = insert(Review).values(
        user_id=user_id,
        book_id=book_id,
        updated_order=next_review_order(user_id),
        **data.model_dump(),
    )
    key = [Review.user_id, Review.book_id]
    if create_only:
        statement = statement.on_conflict_do_nothing(index_elements=key)
    else:
        statement = statement.on_conflict_do_update(
            index_elements=key,
            set_={
                "rating": statement.excluded.rating,
                "text": statement.excluded.text,
                "updated_order": case(
                    (
                        Review.rating != statement.excluded.rating,
                        statement.excluded.updated_order,
                    ),
                    else_=Review.updated_order,
                ),
            },
        )
    try:
        review = await session.scalar(statement.returning(Review))
        if review is None:
            raise HTTPException(409, "Вы уже опубликовали отзыв об этой книге.")
        output = ReviewOut.model_validate(review)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(404, "Book not found") from exc
    return output


async def edit_review(
    session: AsyncSession, user_id: int, book_id: int, data: ReviewPatch
) -> ReviewOut:
    changes = data.model_dump(exclude_unset=True, exclude={"expected"})
    owner = (Review.user_id == user_id, Review.book_id == book_id)
    statement = update(Review).where(*owner)
    for field in changes:
        original = getattr(data.expected, field)
        statement = statement.where(getattr(Review, field) == original)
    if data.rating is not None and data.rating != data.expected.rating:
        changes["updated_order"] = next_review_order(user_id)
    review = await session.scalar(statement.values(**changes).returning(Review))
    if review is None:
        if await session.scalar(select(Review.id).where(*owner)) is None:
            raise HTTPException(404, "Review not found")
        raise HTTPException(409, "Отзыв изменился во время редактирования.")
    output = ReviewOut.model_validate(review)
    await session.commit()
    return output


async def list_reviews(
    session: AsyncSession, book_id: int, offset: int, limit: int
) -> list[ReviewOut]:
    if await session.get(Book, book_id) is None:
        raise HTTPException(404, "Book not found")
    statement = (
        select(Review)
        .where(Review.book_id == book_id)
        .order_by(Review.id)
        .offset(offset)
        .limit(limit)
    )
    return [
        ReviewOut.model_validate(review) for review in await session.scalars(statement)
    ]
