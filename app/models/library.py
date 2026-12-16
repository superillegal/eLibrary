from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class ReadingStatus(StrEnum):
    NOT_STARTED = "not_started"
    READING = "reading"
    COMPLETED = "completed"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str] = mapped_column(String(100))
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(150))


class Author(Base):
    __tablename__ = "authors"
    __table_args__ = (
        UniqueConstraint("full_name", "birth_year", name="uq_author_identity"),
        CheckConstraint("birth_year BETWEEN 1 AND 9999", name="ck_author_year"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))
    birth_year: Mapped[int]


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Book(Base):
    __tablename__ = "books"
    __table_args__ = (
        UniqueConstraint(
            "title", "author_id", "publication_year", name="uq_book_edition"
        ),
        CheckConstraint("publication_year BETWEEN 1 AND 9999", name="ck_book_year"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(250))
    description: Mapped[str] = mapped_column(Text)
    publication_year: Mapped[int] = mapped_column(index=True)
    open_library_id: Mapped[str | None] = mapped_column(
        String(32), unique=True, index=True
    )
    cover_url: Mapped[str | None] = mapped_column(String(255))
    author_id: Mapped[int] = mapped_column(
        ForeignKey("authors.id", ondelete="RESTRICT"), index=True
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )


class Favorite(Base):
    __tablename__ = "favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "book_id", name="uq_favorite_reader_book"),
        Index("ix_favorites_reader_status", "user_id", "reading_status"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    book_id: Mapped[int] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"), index=True
    )
    reading_status: Mapped[ReadingStatus] = mapped_column(
        Enum(
            ReadingStatus,
            values_callable=lambda items: [s.value for s in items],
            native_enum=False,
            create_constraint=True,
            name="ck_reading_status",
        ),
        server_default=ReadingStatus.NOT_STARTED.value,
    )


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("user_id", "book_id", name="uq_review_reader_book"),
        CheckConstraint("rating IN (1, 2, 3, 4, 5)", name="ck_review_rating"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    book_id: Mapped[int] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE"), index=True
    )
    updated_order: Mapped[int] = mapped_column(server_default="0")
    rating: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
