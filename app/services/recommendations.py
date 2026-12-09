from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Book, Favorite, ReadingStatus
from app.schemas.books import BookOut
from app.schemas.personal import RecommendationOut


async def recommend_books(
    session: AsyncSession, user_id: int, offset: int, limit: int
) -> list[RecommendationOut]:
    history = (
        select(Book.id, Book.author_id, Book.category_id)
        .join(Favorite, Favorite.book_id == Book.id)
        .where(
            Favorite.user_id == user_id,
            Favorite.reading_status == ReadingStatus.COMPLETED,
        )
        .cte("reading_history")
    )
    # Each completed book contributes one point for its author and one for its category.
    authors = (
        select(history.c.author_id, func.count().label("points"))
        .group_by(history.c.author_id)
        .cte("author_points")
    )
    categories = (
        select(history.c.category_id, func.count().label("points"))
        .group_by(history.c.category_id)
        .cte("category_points")
    )
    score = (
        func.coalesce(authors.c.points, 0) + func.coalesce(categories.c.points, 0)
    ).label("score")
    statement = (
        select(Book, score)
        .outerjoin(authors, authors.c.author_id == Book.author_id)
        .outerjoin(categories, categories.c.category_id == Book.category_id)
        .where(Book.id.not_in(select(history.c.id)), score > 0)
        .order_by(score.desc(), Book.id)
        .offset(offset)
        .limit(limit)
    )
    return [
        RecommendationOut(**BookOut.model_validate(book).model_dump(), score=points)
        for book, points in await session.execute(statement)
    ]
