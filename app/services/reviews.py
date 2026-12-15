from fastapi import HTTPException
from sqlalchemy import case, func, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Book, Review
from app.schemas.reviews import ReviewOut, ReviewWrite


async def write_review(
    session: AsyncSession, user_id: int, book_id: int, data: ReviewWrite
) -> ReviewOut:
    # SQLite serializes writes. Allocating the next order inside the upsert
    # keeps edits to different editions in the same order as their commits.
    next_order = (
        select(func.coalesce(func.max(Review.updated_order), 0) + 1)
        .where(Review.user_id == user_id)
        .scalar_subquery()
    )
    statement = insert(Review).values(
        user_id=user_id, book_id=book_id, updated_order=next_order, **data.model_dump()
    )
    statement = statement.on_conflict_do_update(
        index_elements=[Review.user_id, Review.book_id],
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
    ).returning(Review)
    try:
        review = (await session.scalars(statement)).one()
        output = ReviewOut.model_validate(review)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(404, "Book not found") from exc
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
