from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.models import Author, Book, Category
from app.schemas.catalog import (
    AuthorCreate,
    AuthorOut,
    AuthorPatch,
    AuthorSnapshot,
    CatalogPatch,
    CategoryCreate,
    CategoryOut,
    CategoryPatch,
    CategorySnapshot,
)
from app.schemas.common import InputModel


async def commit_catalog_change(session: AsyncSession, conflict: str) -> None:
    try:
        await session.commit()
    except (IntegrityError, StaleDataError) as error:
        await session.rollback()
        raise HTTPException(409, conflict) from error


def record_conditions[T: (Book, Author, Category)](
    model: type[T], record_id: int, expected: InputModel | None
) -> list[ColumnElement[bool]]:
    conditions = [model.id == record_id]
    if expected is not None:
        for field, value in expected.model_dump(exclude_unset=True).items():
            conditions.append(getattr(model, field) == value)
    return conditions


async def patch_catalog_record[T: (Book, Author, Category)](
    session: AsyncSession,
    model: type[T],
    record_id: int,
    changes: CatalogPatch,
    expected: CatalogPatch | None,
    duplicate_message: str,
) -> T:
    # Testing the original values in the UPDATE also protects two concurrent writes.
    statement = update(model).where(*record_conditions(model, record_id, expected))
    values = changes.model_dump(exclude_unset=True, exclude={"expected"})
    try:
        record = await session.scalar(statement.values(**values).returning(model))
        if record is None:
            if await session.get(model, record_id) is None:
                raise HTTPException(404, f"{model.__name__} not found")
            raise HTTPException(409, "Запись изменилась во время редактирования.")
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(409, duplicate_message) from error
    return record


async def delete_catalog_record[T: (Book, Author, Category)](
    session: AsyncSession,
    model: type[T],
    record_id: int,
    expected: InputModel | None,
    integrity_message: str,
) -> None:
    statement = delete(model).where(*record_conditions(model, record_id, expected))
    try:
        if await session.scalar(statement.returning(model.id)) is None:
            if await session.get(model, record_id) is None:
                raise HTTPException(404, f"{model.__name__} not found")
            raise HTTPException(412, "Запись изменилась перед удалением.")
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(409, integrity_message) from error


async def get_author(session: AsyncSession, author_id: int) -> Author:
    author = await session.get(Author, author_id)
    if author is None:
        raise HTTPException(404, "Author not found")
    return author


async def get_category(session: AsyncSession, category_id: int) -> Category:
    category = await session.get(Category, category_id)
    if category is None:
        raise HTTPException(404, "Category not found")
    return category


async def authors_with_categories(
    session: AsyncSession, authors: list[Author]
) -> list[AuthorOut]:
    # Fetch distinct categories for the whole page in one query.
    statement = (
        select(Book.author_id, Category)
        .join(Category, Book.category_id == Category.id)
        .where(Book.author_id.in_([author.id for author in authors]))
        .distinct()
        .order_by(Category.id)
    )
    categories: dict[int, list[CategoryOut]] = defaultdict(list)
    for author_id, category in await session.execute(statement):
        categories[author_id].append(CategoryOut.model_validate(category))
    return [
        AuthorOut(
            id=author.id,
            full_name=author.full_name,
            birth_year=author.birth_year,
            categories=categories[author.id],
        )
        for author in authors
    ]


async def list_authors(
    session: AsyncSession, offset: int, limit: int
) -> list[AuthorOut]:
    statement = select(Author).order_by(Author.id).offset(offset).limit(limit)
    authors = list(await session.scalars(statement))
    return await authors_with_categories(session, authors)


async def create_author(session: AsyncSession, data: AuthorCreate) -> AuthorOut:
    author = Author(**data.model_dump())
    session.add(author)
    await commit_catalog_change(session, "Author already exists")
    return AuthorOut(id=author.id, categories=[], **data.model_dump())


async def update_author(
    session: AsyncSession, author_id: int, data: AuthorPatch
) -> AuthorOut:
    author = await patch_catalog_record(
        session, Author, author_id, data, data.expected, "Author already exists"
    )
    return (await authors_with_categories(session, [author]))[0]


async def delete_author(
    session: AsyncSession, author_id: int, expected: AuthorSnapshot | None = None
) -> None:
    await delete_catalog_record(
        session, Author, author_id, expected, "Author is used by a book"
    )


async def list_categories(
    session: AsyncSession, offset: int, limit: int
) -> list[Category]:
    statement = select(Category).order_by(Category.id).offset(offset).limit(limit)
    return list(await session.scalars(statement))


async def create_category(session: AsyncSession, data: CategoryCreate) -> Category:
    category = Category(name=data.name)
    session.add(category)
    await commit_catalog_change(session, "Category already exists")
    return category


async def update_category(
    session: AsyncSession, category_id: int, data: CategoryPatch
) -> Category:
    return await patch_catalog_record(
        session, Category, category_id, data, data.expected, "Category already exists"
    )


async def delete_category(
    session: AsyncSession, category_id: int, expected: CategorySnapshot | None = None
) -> None:
    await delete_catalog_record(
        session, Category, category_id, expected, "Category is used by a book"
    )
