from contextlib import closing
from io import StringIO
from pathlib import Path
from sqlite3 import IntegrityError as SQLiteIntegrityError
from sqlite3 import connect

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.db.migrations import migration_connection
from app.db.session import build_engine


ROOT = Path(__file__).resolve().parents[1]
TABLES = {"users", "authors", "categories", "books", "favorites", "reviews"}


@pytest.fixture
def configured_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Config]:
    path = tmp_path / "schema-test.sqlite3"
    url = f"sqlite+aiosqlite:///{path}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    return path, config


@pytest.fixture
def migrated_database(configured_database: tuple[Path, Config]) -> tuple[Path, Config]:
    path, config = configured_database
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


def test_open_library_migration_preserves_reader_data(
    migrated_database: tuple[Path, Config],
) -> None:
    path, config = migrated_database
    command.downgrade(config, "0001")
    with closing(connect(path)) as db:
        db.executescript(
            """
            INSERT INTO authors (full_name, birth_year) VALUES ('Автор', 1800);
            INSERT INTO categories (name) VALUES ('Классика');
            INSERT INTO users (username, first_name, last_name, password_hash)
                VALUES ('reader', 'А.', 'Б.', 'hash');
            INSERT INTO books (title, description, publication_year, author_id, category_id)
                VALUES ('Книга', 'Текст', 1850, 1, 1), ('Продолжение', 'Текст', 1852, 1, 1);
            INSERT INTO favorites (user_id, book_id, reading_status)
                VALUES (1, 2, 'completed');
            INSERT INTO reviews (user_id, book_id, rating, text)
                VALUES (1, 2, 5, 'Отзыв');
            """
        )

    command.upgrade(config, "0002")
    with closing(connect(path)) as db:
        assert db.execute(
            "SELECT open_library_id, cover_url FROM books"
        ).fetchall() == [(None, None), (None, None)]
        with db:
            db.execute("UPDATE books SET open_library_id = 'OL10W' WHERE id = 1")
            with pytest.raises(SQLiteIntegrityError):
                db.execute("UPDATE books SET open_library_id = 'OL10W' WHERE id = 2")

    command.upgrade(config, "head")
    with closing(connect(path)) as db, db:
        assert db.execute(
            "SELECT id, open_library_id FROM books ORDER BY id"
        ).fetchall() == [(1, "OL10W"), (2, None)]
        assert db.execute("SELECT id, book_id FROM favorites").fetchall() == [(1, 2)]
        assert db.execute(
            "SELECT id, book_id, updated_order FROM reviews"
        ).fetchall() == [(1, 2, 1)]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        insert = (
            "INSERT INTO books(title, description, publication_year, author_id, category_id) "
            "VALUES (?, 'Текст', 2000, 1, 1)"
        )
        first = db.execute(insert, ("Первая",)).lastrowid
        db.execute("DELETE FROM books WHERE id = ?", (first,))
        second = db.execute(insert, ("Вторая",)).lastrowid
        assert second > first
        db.execute("DELETE FROM books WHERE id = ?", (second,))

    command.downgrade(config, "0001")
    with closing(connect(path)) as db:
        assert db.execute("SELECT id, title FROM books ORDER BY id").fetchall() == [
            (1, "Книга"),
            (2, "Продолжение"),
        ]
        assert db.execute(
            "SELECT book_id, reading_status FROM favorites"
        ).fetchall() == [(2, "completed")]
        assert db.execute("SELECT book_id, rating, text FROM reviews").fetchall() == [
            (2, 5, "Отзыв")
        ]
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("offline", [False, True])
def test_stable_ids_migration_preserves_library_and_book_sequence(
    configured_database: tuple[Path, Config], offline: bool
) -> None:
    path, config = configured_database
    command.upgrade(config, "0004")
    with closing(connect(path)) as db:
        db.executescript(
            """
            PRAGMA foreign_keys=ON;
            INSERT INTO authors VALUES (12, 'Автор', 1800);
            INSERT INTO categories VALUES (14, 'Проза');
            INSERT INTO users VALUES (7, 'А.', 'Б.', 'reader', 'hash');
            INSERT INTO books VALUES
                (17, 'Книга', 'Текст', 1850, 12, 14, 'OL10W', 'https://example.org/1.jpg'),
                (97, 'Удалённая', 'Текст', 1851, 12, 14, NULL, NULL);
            DELETE FROM books WHERE id = 97;
            INSERT INTO favorites VALUES (32, 7, 17, 'completed');
            INSERT INTO reviews VALUES (4, 7, 17, 5, 'Отзыв', 23);
            """
        )
        contents = {
            table: db.execute(f"SELECT * FROM {table}").fetchall() for table in TABLES
        }
        indexes = db.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='index' ORDER BY name"
        ).fetchall()

    for migrate, revision_range in [
        (command.upgrade, "0004:0005"),
        (command.downgrade, "0005:0004"),
    ]:
        target = revision_range.split(":")[1]
        if offline:
            output = StringIO()
            config.output_buffer = output
            migrate(config, revision_range, sql=True)
            with closing(connect(path)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.executescript(output.getvalue())
                assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
        else:
            migrate(config, target)

        with closing(connect(path)) as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
                target,
            )
            assert db.execute(
                "SELECT seq FROM sqlite_sequence WHERE name='books'"
            ).fetchone() == (97,)
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert (
                db.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='index' ORDER BY name"
                ).fetchall()
                == indexes
            )
            for table, rows in contents.items():
                assert db.execute(f"SELECT * FROM {table}").fetchall() == rows
            for table in ("authors", "categories", "favorites"):
                ddl = db.execute(
                    "SELECT sql FROM sqlite_master WHERE name=?", (table,)
                ).fetchone()[0]
                assert ("AUTOINCREMENT" in ddl) == (target == "0005")
                if target == "0005":
                    seq = db.execute(
                        "SELECT seq FROM sqlite_sequence WHERE name=?", (table,)
                    ).fetchone()
                    assert seq == (contents[table][0][0],)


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


@pytest.mark.parametrize("offline", [False, True])
def test_category_cleanup_preserves_links_and_retired_ids(
    configured_database: tuple[Path, Config], offline: bool
) -> None:
    path, config = configured_database
    command.upgrade(config, "0005")
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("INSERT INTO authors VALUES (1, 'Автор', 1800)")
        db.execute("INSERT INTO users VALUES (1, 'А.', 'Б.', 'reader', 'hash')")
        # A later canonical record wins over its older variant. When all spellings
        # need trimming the earliest ID survives.
        rows = [
            (2, "Проза\u202f"),
            (7, "Проза"),
            (8, "Учебная литература\t"),
            (20, "Учебная литература\u3000\u00a0"),
        ]
        db.executemany("INSERT INTO categories VALUES (?, ?)", rows)
        db.execute("INSERT INTO categories VALUES (30, 'Удалённая категория')")
        db.execute("DELETE FROM categories WHERE id=30")
        db.executemany(
            "INSERT INTO books (id, title, description, publication_year, "
            "author_id, category_id, open_library_id) VALUES (?, ?, ?, 2000, 1, ?, ?)",
            [
                (i, f"Книга {i}", "Строка 1\nСтрока 2\u2028", cat, f"OL{i}W")
                for i, (cat, _) in enumerate(rows, 1)
            ],
        )
        db.execute("INSERT INTO favorites VALUES (1, 1, 4, 'completed')")
        db.execute("INSERT INTO reviews VALUES (1, 1, 4, 5, 'Отзыв', 4)")

    for migrate, revision_range in [
        (command.upgrade, "0005:0006"),
        (command.downgrade, "0006:0005"),
    ]:
        target = revision_range.split(":")[1]
        if offline:
            config.output_buffer = StringIO()
            migrate(config, revision_range, sql=True)
            with closing(connect(path)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.executescript(config.output_buffer.getvalue())
                assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
        else:
            migrate(config, target)
        with closing(connect(path)) as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
                target,
            )
            assert db.execute(
                "SELECT id, name FROM categories ORDER BY id"
            ).fetchall() == [(7, "Проза"), (8, "Учебная литература")]
            assert db.execute(
                "SELECT id, category_id, description FROM books ORDER BY id"
            ).fetchall() == [
                (i, cat, "Строка 1\nСтрока 2") for i, cat in enumerate([7, 7, 8, 8], 1)
            ]
            assert db.execute("SELECT book_id FROM favorites").fetchall() == [(4,)]
            assert db.execute("SELECT book_id FROM reviews").fetchall() == [(4,)]
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute(
                "SELECT seq FROM sqlite_sequence WHERE name='categories'"
            ).fetchone() == (30,)
            # Roll back this test insert so the same high-water mark can be checked after downgrade.
            assert (
                db.execute("INSERT INTO categories (name) VALUES ('Новая')").lastrowid
                > 30
            )


def test_interrupted_ddl_is_rolled_back_and_upgrade_can_retry(
    migrated_database: tuple[Path, Config],
) -> None:
    path, config = migrated_database
    command.downgrade(config, "0001")

    def interrupt(_conn, _cursor, statement, _params, _context, _many):
        if statement.startswith("ALTER TABLE books ADD COLUMN cover_url"):
            raise RuntimeError("interrupted ALTER")

    event.listen(Engine, "before_cursor_execute", interrupt)
    try:
        with pytest.raises(RuntimeError, match="interrupted ALTER"):
            command.upgrade(config, "head")
    finally:
        event.remove(Engine, "before_cursor_execute", interrupt)

    with closing(connect(path)) as db:
        assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
            "0001",
        )
        assert "open_library_id" not in {
            col[1] for col in db.execute("PRAGMA table_info(books)")
        }
    command.upgrade(config, "head")
    command.check(config)


def test_upgrade_recovers_partially_applied_older_revision(
    migrated_database: tuple[Path, Config],
) -> None:
    path, config = migrated_database
    command.downgrade(config, "0001")
    with closing(connect(path)) as db, db:
        db.execute("ALTER TABLE books ADD COLUMN open_library_id VARCHAR(32)")
    command.upgrade(config, "head")
    command.check(config)


def test_offline_sql_upgrades_fresh_sqlite(tmp_path: Path) -> None:
    output = StringIO()
    config = Config(str(ROOT / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "head", sql=True)
    with closing(connect(tmp_path / "offline.db")) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(output.getvalue())
        assert "updated_order" in {
            row[1] for row in db.execute("PRAGMA table_info(reviews)")
        }
        assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
        ddl = db.execute("SELECT sql FROM sqlite_master WHERE name='books'").fetchone()[
            0
        ]
        assert "AUTOINCREMENT" in ddl


async def test_migration_checks_foreign_keys_before_committing(
    migrated_database: tuple[Path, Config],
) -> None:
    path, _ = migrated_database
    engine = build_engine(f"sqlite+aiosqlite:///{path}")
    try:
        with pytest.raises(RuntimeError, match="foreign keys"):
            async with migration_connection(engine) as connection:
                await connection.exec_driver_sql(
                    "INSERT INTO favorites(user_id, book_id) VALUES (10, 20)"
                )
        async with engine.connect() as connection:
            assert (
                await connection.exec_driver_sql("PRAGMA foreign_keys")
            ).scalar_one() == 1
            assert (
                await connection.exec_driver_sql("SELECT COUNT(*) FROM favorites")
            ).scalar_one() == 0
    finally:
        await engine.dispose()
