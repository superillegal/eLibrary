from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine


@asynccontextmanager
async def migration_connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as connection:
        # SQLite's table rebuild must not cascade deletes to referencing tables.
        # PRAGMA foreign_keys can only change outside a SQLite transaction.
        await connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        await connection.commit()
        try:
            async with connection.begin():
                # sqlite3's legacy mode does not start a transaction for DDL.
                # Take the writer lock before Alembic reads the current revision.
                await connection.exec_driver_sql("BEGIN IMMEDIATE")
                yield connection
                violation = await connection.exec_driver_sql("PRAGMA foreign_key_check")
                if violation.first() is not None:
                    raise RuntimeError("Migration would leave invalid foreign keys")
        finally:
            await connection.exec_driver_sql("PRAGMA foreign_keys=ON")


def upgrade_schema(connection: Connection) -> None:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    command.upgrade(config, "head")
