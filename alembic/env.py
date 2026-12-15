import asyncio
import os

from alembic import context
from sqlalchemy.engine import Connection

from app.core.config import DEFAULT_DATABASE_URL
from app.db.migrations import migration_connection
from app.db.session import build_engine
from app.models import Base


config = context.config
url = (
    os.getenv("DATABASE_URL")
    or config.get_main_option("sqlalchemy.url")
    or DEFAULT_DATABASE_URL
)


def migrate(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=Base.metadata, render_as_batch=True
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = build_engine(url)
    try:
        async with migration_connection(engine) as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(
        url=url,
        target_metadata=Base.metadata,
        literal_binds=True,
        transactional_ddl=True,
    )
    context.execute("PRAGMA foreign_keys=OFF")
    with context.begin_transaction():
        context.run_migrations()
    context.execute("PRAGMA foreign_keys=ON")
elif "connection" in config.attributes:
    migrate(config.attributes["connection"])
else:
    asyncio.run(run_online())
