from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Book, Review
from app.schemas.books import (
    BookCreate,
    BookDetail,
    BookOut,
    BookPatch,
    BookSnapshot,
    BookWithRating,
)
from app.schemas.reviews import ReviewOut
from app.services.catalog import (
    commit_catalog_change,
    delete_catalog_record,
    get_author,
    get_category,
    patch_catalog_record,
)


async def get_book(session: AsyncSession, book_id: int) -> Book:
    book = await session.get(Book, book_id)
    if book is None:
        raise HTTPException(404, "Book not found")
    return book


async def get_book_detail(session: AsyncSession, book_id: int) -> BookDetail:
    book = await get_book(session, book_id)
    statement = select(Review).where(Review.book_id == book_id).order_by(Review.id)
    reviews = [ReviewOut.model_validate(r) for r in await session.scalars(statement)]
    average = (
        sum(review.rating for review in reviews) / len(reviews) if reviews else None
    )
    return BookDetail(
        **BookOut.model_validate(book).model_dump(),
        average_rating=average,
        reviews=reviews,
    )


async def list_books(
    session: AsyncSession,
    search: str | None,
    author_id: int | None,
    category_id: int | None,
    publication_year: int | None,
    offset: int,
    limit: int,
) -> list[BookWithRating]:
    statement = (
        select(Book, func.avg(Review.rating))
        .outerjoin(Review, Review.book_id == Book.id)
        .group_by(Book.id)
    )
    if search is not None:
        # instr treats %, _ and quotes as ordinary characters. casefold covers
        # Cyrillic titles as well as Latin titles, unlike SQLite's built-in lower.
        statement = statement.where(
            func.instr(func.casefold(Book.title), search.casefold()) > 0
        )
    if author_id is not None:
        statement = statement.where(Book.author_id == author_id)
    if category_id is not None:
        statement = statement.where(Book.category_id == category_id)
    if publication_year is not None:
        statement = statement.where(Book.publication_year == publication_year)
    statement = statement.order_by(Book.id).offset(offset).limit(limit)
    return [
        BookWithRating(
            **BookOut.model_validate(book).model_dump(), average_rating=rating
        )
        for book, rating in await session.execute(statement)
    ]


async def create_book(session: AsyncSession, data: BookCreate) -> Book:
    await get_author(session, data.author_id)
    await get_category(session, data.category_id)
    book = Book(**data.model_dump())
    session.add(book)
    await commit_catalog_change(session, "Book conflicts with the current catalog")
    return book


async def update_book(session: AsyncSession, book_id: int, data: BookPatch) -> Book:
    if data.author_id is not None:
        await get_author(session, data.author_id)
    if data.category_id is not None:
        await get_category(session, data.category_id)
    return await patch_catalog_record(
        session,
        Book,
        book_id,
        data,
        data.expected,
        "Book conflicts with the current catalog",
    )


async def delete_book(
    session: AsyncSession, book_id: int, expected: BookSnapshot | None = None
) -> None:
    await delete_catalog_record(
        session, Book, book_id, expected, "Book could not be deleted"
    )
