"""Preserve the order in which a reader last changed their ratings."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reviews",
        sa.Column("updated_order", sa.Integer(), nullable=False, server_default="0"),
    )
    # Existing rows have only their insertion order available.
    op.execute("UPDATE reviews SET updated_order = id")


def downgrade() -> None:
    op.drop_column("reviews", "updated_order")
