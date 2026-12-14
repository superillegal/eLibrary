"""Store Open Library work identifiers and cover URLs."""

import sqlalchemy as sa
from alembic import op


revision: str = "0002"
down_revision: str = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("books", sa.Column("open_library_id", sa.String(32), nullable=True))
    op.add_column("books", sa.Column("cover_url", sa.String(255), nullable=True))
    op.create_index(
        "ix_books_open_library_id", "books", ["open_library_id"], unique=True
    )


def downgrade() -> None:
    # Native ALTER avoids dropping the parent table and cascading to reviews/favorites.
    op.drop_index("ix_books_open_library_id", table_name="books")
    op.drop_column("books", "cover_url")
    op.drop_column("books", "open_library_id")
