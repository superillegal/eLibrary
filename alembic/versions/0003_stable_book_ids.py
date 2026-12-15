"""Stop reusing retired public book IDs in SQLite."""

from alembic import op


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def rebuild_books(autoincrement: bool) -> None:
    # SQLite cannot alter an existing primary key. Keep the 0002 schema
    # here explicitly so this migration also works in Alembic's SQL mode.
    modifier = " AUTOINCREMENT" if autoincrement else ""
    op.execute(f"""
        CREATE TABLE books_rebuild (
            id INTEGER NOT NULL PRIMARY KEY{modifier},
            title VARCHAR(250) NOT NULL,
            description TEXT NOT NULL,
            publication_year INTEGER NOT NULL,
            author_id INTEGER NOT NULL,
            category_id INTEGER NOT NULL,
            open_library_id VARCHAR(32),
            cover_url VARCHAR(255),
            FOREIGN KEY (author_id) REFERENCES authors (id) ON DELETE RESTRICT,
            FOREIGN KEY (category_id) REFERENCES categories (id) ON DELETE RESTRICT,
            CONSTRAINT ck_book_year CHECK (publication_year BETWEEN 1 AND 9999),
            CONSTRAINT uq_book_edition UNIQUE (title, author_id, publication_year)
        )
    """)
    columns = (
        "id, title, description, publication_year, author_id, category_id, "
        "open_library_id, cover_url"
    )
    op.execute(f"INSERT INTO books_rebuild ({columns}) SELECT {columns} FROM books")
    op.drop_table("books")
    op.rename_table("books_rebuild", "books")
    for field in ("author_id", "category_id", "publication_year"):
        op.create_index(f"ix_books_{field}", "books", [field])
    op.create_index(
        "ix_books_open_library_id", "books", ["open_library_id"], unique=True
    )


def upgrade() -> None:
    rebuild_books(autoincrement=True)


def downgrade() -> None:
    rebuild_books(autoincrement=False)
