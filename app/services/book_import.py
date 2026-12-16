from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Author, Book, Category
from app.schemas.open_library import SearchItem, WorkMetadata
from app.services.open_library import OpenLibrary


async def link_local_books(session: AsyncSession, items: list[SearchItem]) -> None:
    if not items:
        return
    work_ids = {item.work_id for item in items}
    rows = await session.execute(
        select(Book.open_library_id, Book.id).where(Book.open_library_id.in_(work_ids))
    )
    local_ids = dict(rows.all())
    for item in items:
        item.local_book_id = local_ids.get(item.work_id)


async def resolve_author(session: AsyncSession, work: WorkMetadata) -> int:
    matching = select(Author.id).where(Author.full_name == work.author_name)
    if work.birth_year is None:
        candidates = (await session.scalars(matching.limit(2))).all()
        if len(candidates) != 1:
            raise HTTPException(
                422, "Для нового или одноимённого автора нужен год рождения."
            )
        return candidates[0]

    await session.execute(
        insert(Author)
        .values(full_name=work.author_name, birth_year=work.birth_year)
        .on_conflict_do_nothing(index_elements=["full_name", "birth_year"])
    )
    return (
        await session.scalars(matching.where(Author.birth_year == work.birth_year))
    ).one()


async def check_duplicate(session: AsyncSession, work_id: str) -> None:
    existing = await session.scalar(
        select(Book.id).where(Book.open_library_id == work_id)
    )
    if existing is not None:
        raise HTTPException(
            409,
            "Произведение уже есть в каталоге.",
            headers={"Location": f"/api/books/{existing}"},
        )


async def import_work(
    session: AsyncSession, library: OpenLibrary, work_id: str
) -> Book:
    await check_duplicate(session, work_id)
    # Release the connection used for authentication and lookup during remote I/O.
    await session.rollback()
    work = await library.fetch_work(work_id)

    try:
        async with session.begin():
            author_id = await resolve_author(session, work)
            await session.execute(
                insert(Category)
                .values(name=work.category)
                .on_conflict_do_nothing(index_elements=["name"])
            )
            category_id = (
                await session.scalars(
                    select(Category.id).where(Category.name == work.category)
                )
            ).one()
            book = Book(
                title=work.title,
                description=work.description,
                publication_year=work.publication_year,
                author_id=author_id,
                category_id=category_id,
                open_library_id=work.work_id,
                cover_url=work.cover_url,
            )
            session.add(book)
    except IntegrityError as exc:
        # A concurrent importer may already have committed this work.
        await check_duplicate(session, work_id)
        raise HTTPException(
            409, "Произведение или такое издание уже есть в каталоге."
        ) from exc
    return book
