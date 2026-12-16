"""Merge category names and clean descriptions truncated on whitespace."""

from alembic import op


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# Unicode code points removed by Python's str.rstrip(), frozen for standalone SQL.
WHITESPACE = (
    "char(9,10,11,12,13,28,29,30,31,32,133,160,5760,"
    "8192,8193,8194,8195,8196,8197,8198,8199,8200,8201,8202,8232,8233,8239,8287,12288)"
)


def upgrade() -> None:
    op.execute("""
        CREATE TEMP TABLE category_cleanup_0006 (
            id INTEGER PRIMARY KEY,
            keep_id INTEGER NOT NULL,
            clean_name TEXT NOT NULL
        )
    """)
    op.execute(f"""
        INSERT INTO category_cleanup_0006 (id, keep_id, clean_name)
        WITH trimmed AS (
            SELECT id, name, rtrim(name, {WHITESPACE}) AS clean_name FROM categories
        ), ranked AS (
            SELECT id, name, clean_name, first_value(id) OVER (
                PARTITION BY clean_name ORDER BY (name = clean_name) DESC, id
            ) AS keep_id
            FROM trimmed
        )
        SELECT id, keep_id, clean_name FROM ranked
        WHERE name <> clean_name AND clean_name <> ''
    """)
    # Redirect every book before removing duplicates. Updating in place preserves
    # the sequence, including IDs retired before or during this migration.
    op.execute("""
        UPDATE books SET category_id = (
            SELECT keep_id FROM category_cleanup_0006 WHERE id = books.category_id
        )
        WHERE category_id IN (SELECT id FROM category_cleanup_0006 WHERE id <> keep_id)
    """)
    op.execute("""
        DELETE FROM categories WHERE id IN (
            SELECT id FROM category_cleanup_0006 WHERE id <> keep_id
        )
    """)
    op.execute("""
        UPDATE categories SET name = (
            SELECT clean_name FROM category_cleanup_0006 WHERE id = categories.id
        )
        WHERE id IN (SELECT id FROM category_cleanup_0006 WHERE id = keep_id)
    """)
    op.execute("DROP TABLE category_cleanup_0006")
    clean_description = f"rtrim(description, {WHITESPACE})"
    op.execute(f"""
        UPDATE books SET description = {clean_description}
        WHERE open_library_id IS NOT NULL
          AND description <> {clean_description} AND {clean_description} <> ''
    """)


def downgrade() -> None:
    """Keep the corrected text and links at 0005. Exact pre-upgrade data needs a backup."""
