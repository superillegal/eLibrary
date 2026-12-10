from pathlib import Path
from sqlite3 import connect

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from app.db.session import build_engine


ROOT = Path(__file__).resolve().parents[1]
TABLES = {"users", "authors", "categories", "books", "favorites", "reviews"}


@pytest.fixture
def migrated_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Config]:
    path = tmp_path / "schema-test.sqlite3"
    url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    return path, config


def tables_in(path: Path) -> set[str]:
    connection = connect(path)
    try:
        return {
            name
            for (name,) in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    finally:
        connection.close()


def test_migration_round_trip(migrated_database: tuple[Path, Config]) -> None:
    path, config = migrated_database
    assert TABLES.issubset(tables_in(path))
    command.check(config)
    command.downgrade(config, "base")
    assert TABLES.isdisjoint(tables_in(path))
    command.upgrade(config, "head")
    assert TABLES.issubset(tables_in(path))
    command.check(config)


async def test_sqlite_constraints_and_deletions(
    migrated_database: tuple[Path, Config],
) -> None:
    path, _ = migrated_database
    engine = build_engine(f"sqlite+aiosqlite:///{path}")
    try:
        async with engine.begin() as connection:
            sql = connection.exec_driver_sql
            assert (await sql("PRAGMA foreign_keys")).scalar_one() == 1
            await sql(
                "INSERT INTO users (first_name, last_name, username, password_hash) "
                "VALUES (?, ?, ?, ?)",
                [("А.", "Первый", "alice", "hash"), ("Б.", "Второй", "bob", "hash")],
            )
            await sql(
                "INSERT INTO authors (full_name, birth_year) VALUES ('Автор', 1800)"
            )
            await sql("INSERT INTO categories (name) VALUES ('Романы')")
            await sql(
                "INSERT INTO books (title, description, publication_year, author_id, category_id) "
                "VALUES ('Книга', 'Текст', 1850, 1, 1)"
            )
            favorite = "INSERT INTO favorites (user_id, book_id, reading_status) VALUES (?, ?, ?)"
            review = "INSERT INTO reviews (user_id, book_id, rating, text) VALUES (?, ?, ?, ?)"
            await sql(favorite, [(1, 1, "completed"), (2, 1, "reading")])
            await sql(review, [(1, 1, 5, "Хорошо"), (2, 1, 4, "Прочитано")])

            for statement, values in [
                (favorite, (1, 1, "not_started")),
                (review, (2, 1, 5, "Дубликат")),
                ("UPDATE reviews SET rating = ? WHERE user_id = 1", (6,)),
                (
                    "UPDATE favorites SET reading_status = ? WHERE user_id = 1",
                    ("wrong",),
                ),
                (favorite, (1, 999, "reading")),
                (review, (999, 1, 5, "нет пользователя")),
                ("DELETE FROM authors WHERE id = ?", (1,)),
                ("DELETE FROM categories WHERE id = ?", (1,)),
            ]:
                with pytest.raises(IntegrityError):
                    await sql(statement, values)

            # Removing a user clears only that reader's rows, preserving the catalog.
            await sql("DELETE FROM users WHERE id = 1")
            for table in ("favorites", "reviews"):
                assert (await sql(f"SELECT user_id FROM {table}")).scalars().all() == [
                    2
                ]
            assert (await sql("SELECT COUNT(*) FROM books")).scalar_one() == 1

            await sql("DELETE FROM books WHERE id = 1")
            for table in ("favorites", "reviews"):
                assert (await sql(f"SELECT COUNT(*) FROM {table}")).scalar_one() == 0
            assert (await sql("SELECT COUNT(*) FROM users")).scalar_one() == 1
            assert (await sql("PRAGMA foreign_key_check")).all() == []
    finally:
        await engine.dispose()
