import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Author, Book, Category, Favorite, ReadingStatus, Review
from app.schemas.books import BookOut
from app.schemas.open_library import UNCATEGORIZED
from app.schemas.personal import RecommendationOut
from app.services.shelf_content import ShelfBook
from app.services.shelf_ranking import rank_shelf


async def recommend_books(
    session: AsyncSession, user_id: int, offset: int, limit: int
) -> list[RecommendationOut]:
    completed = set(
        await session.scalars(
            select(Favorite.book_id).where(
                Favorite.user_id == user_id,
                Favorite.reading_status == ReadingStatus.COMPLETED,
            )
        )
    )
    reviews = [
        (book_id, rating)
        for book_id, rating in await session.execute(
            select(Review.book_id, Review.rating)
            .where(Review.user_id == user_id)
            .order_by(Review.updated_order, Review.id)
        )
    ]
    if not completed and not any(stars >= 4 for _, stars in reviews):
        return []
    books = {}
    catalog = []
    for book, author, birth_year, category in await session.execute(
        select(Book, Author.full_name, Author.birth_year, Category.name)
        .join(Author, Author.id == Book.author_id)
        .join(Category, Category.id == Book.category_id)
    ):
        books[book.id] = (book, author)
        catalog.append(
            ShelfBook(
                book.id,
                book.title,
                book.description,
                book.author_id,
                None if category == UNCATEGORIZED else book.category_id,
                author,
                birth_year,
                book.open_library_id,
            )
        )
    ranked = await asyncio.to_thread(rank_shelf, catalog, completed, reviews)
    return [
        RecommendationOut(
            **BookOut.model_validate(books[pick.book_id][0]).model_dump(),
            author_name=books[pick.book_id][1],
            score=pick.score,
            relevance=pick.relevance,
            reasons=pick.reasons,
        )
        for pick in ranked[offset : offset + limit]
    ]
