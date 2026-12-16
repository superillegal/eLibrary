"""Stop reusing retired author, category and favorite IDs."""

from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def rebuild_table(
    name: str, columns: str, definition: str, autoincrement: bool
) -> None:
    modifier = " AUTOINCREMENT" if autoincrement else ""
    op.execute(f"""
        CREATE TABLE {name}_rebuild (
            id INTEGER NOT NULL PRIMARY KEY{modifier},
            {definition}
        )
    """)
    op.execute(
        f"INSERT INTO {name}_rebuild (id, {columns}) SELECT id, {columns} FROM {name}"
    )
    op.drop_table(name)
    op.rename_table(f"{name}_rebuild", name)


def rebuild(autoincrement: bool) -> None:
    # Freeze the 0004 definitions so Alembic can also generate standalone SQL.
    # Keep books in place, including its high-water mark for deleted book IDs.
    rebuild_table(
        "authors",
        "full_name, birth_year",
        """
            full_name VARCHAR(200) NOT NULL,
            birth_year INTEGER NOT NULL,
            CONSTRAINT ck_author_year CHECK (birth_year BETWEEN 1 AND 9999),
            CONSTRAINT uq_author_identity UNIQUE (full_name, birth_year)
        """,
        autoincrement,
    )
    rebuild_table(
        "categories",
        "name",
        """
            name VARCHAR(100) NOT NULL,
            UNIQUE (name)
        """,
        autoincrement,
    )
    rebuild_table(
        "favorites",
        "user_id, book_id, reading_status",
        """
            user_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            reading_status VARCHAR(11) DEFAULT 'not_started' NOT NULL,
            FOREIGN KEY (book_id) REFERENCES books (id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
            CONSTRAINT ck_reading_status CHECK (reading_status IN ('not_started', 'reading', 'completed')),
            CONSTRAINT uq_favorite_reader_book UNIQUE (user_id, book_id)
        """,
        autoincrement,
    )
    op.create_index("ix_favorites_book_id", "favorites", ["book_id"])
    op.create_index(
        "ix_favorites_reader_status", "favorites", ["user_id", "reading_status"]
    )


def upgrade() -> None:
    rebuild(autoincrement=True)


def downgrade() -> None:
    rebuild(autoincrement=False)
