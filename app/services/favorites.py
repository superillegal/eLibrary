from typing import Never

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Book, Favorite, ReadingStatus
from app.schemas.books import BookOut
from app.schemas.personal import FavoriteOut


def favorite_output(favorite: Favorite, book: Book) -> FavoriteOut:
    return FavoriteOut(
        id=favorite.id,
        user_id=favorite.user_id,
        book_id=favorite.book_id,
        reading_status=favorite.reading_status,
        book=BookOut.model_validate(book),
    )


async def list_favorites(
    session: AsyncSession,
    user_id: int,
    reading_status: ReadingStatus | None,
    offset: int,
    limit: int,
    *,
    book_id: int | None = None,
) -> list[FavoriteOut]:
    query = select(Favorite, Book).join(Book).where(Favorite.user_id == user_id)
    if book_id is not None:
        query = query.where(Favorite.book_id == book_id)
    if reading_status is not None:
        query = query.where(Favorite.reading_status == reading_status)
    result = await session.execute(
        query.order_by(Favorite.id).offset(offset).limit(limit)
    )
    return [favorite_output(favorite, book) for favorite, book in result]


async def add_favorite(
    session: AsyncSession, user_id: int, book_id: int
) -> FavoriteOut:
    statement = (
        insert(Favorite)
        .values(
            user_id=user_id, book_id=book_id, reading_status=ReadingStatus.NOT_STARTED
        )
        .on_conflict_do_nothing(index_elements=[Favorite.user_id, Favorite.book_id])
        .returning(Favorite)
    )
    try:
        favorite = await session.scalar(statement)
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(404, "Book not found") from exc
    if favorite is None:
        raise HTTPException(409, "Book is already in favorites")
    book = (await session.scalars(select(Book).where(Book.id == book_id))).one()
    output = favorite_output(favorite, book)
    await session.commit()
    return output


async def raise_access_error(session: AsyncSession, favorite_id: int) -> Never:
    owner = await session.scalar(
        select(Favorite.user_id).where(Favorite.id == favorite_id)
    )
    if owner is None:
        raise HTTPException(404, "Favorite not found")
    raise HTTPException(403, "Favorite belongs to another user")


async def update_favorite(
    session: AsyncSession, user_id: int, favorite_id: int, reading_status: ReadingStatus
) -> FavoriteOut:
    statement = (
        update(Favorite)
        .where(Favorite.id == favorite_id, Favorite.user_id == user_id)
        .values(reading_status=reading_status)
        .returning(Favorite)
    )
    favorite = await session.scalar(statement)
    if favorite is None:
        await raise_access_error(session, favorite_id)
    book = (
        await session.scalars(select(Book).where(Book.id == favorite.book_id))
    ).one()
    output = favorite_output(favorite, book)
    await session.commit()
    return output


async def delete_favorite(
    session: AsyncSession, user_id: int, favorite_id: int
) -> None:
    statement = (
        delete(Favorite)
        .where(Favorite.id == favorite_id, Favorite.user_id == user_id)
        .returning(Favorite.id)
    )
    if await session.scalar(statement) is None:
        await raise_access_error(session, favorite_id)
    await session.commit()
