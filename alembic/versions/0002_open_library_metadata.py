"""Store Open Library work identifiers and cover URLs."""

import sqlalchemy as sa
from alembic import context, op


revision: str = "0002"
down_revision: str = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Older installs could commit either ALTER before Alembic stamped 0002.
    columns = set()
    if not context.is_offline_mode():
        columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("books")}
    if "open_library_id" not in columns:
        op.add_column("books", sa.Column("open_library_id", sa.String(32)))
    if "cover_url" not in columns:
        op.add_column("books", sa.Column("cover_url", sa.String(255)))
    op.create_index(
        "ix_books_open_library_id",
        "books",
        ["open_library_id"],
        unique=True,
        if_not_exists=True,
    )


def downgrade() -> None:
    # Native ALTER avoids dropping the parent table and cascading to reviews/favorites.
    op.drop_index("ix_books_open_library_id", table_name="books")
    op.drop_column("books", "cover_url")
    op.drop_column("books", "open_library_id")
