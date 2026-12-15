from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api import auth, open_library
from app.api import recommendations
from app.api import reviews
from app.api import favorites
from app.api import books
from app.api import catalog
from app.core.config import Settings
from app.db.migrations import migration_connection, upgrade_schema
from app.db.session import build_engine
from app.services.open_library import OpenLibrary


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configuration = settings or Settings.from_env()
        engine = build_engine(configuration.database_url)
        try:
            async with migration_connection(engine) as connection:
                await connection.run_sync(upgrade_schema)
            application.state.settings = configuration
            application.state.session_factory = async_sessionmaker(
                engine, expire_on_commit=False
            )
            async with httpx.AsyncClient(
                base_url="https://openlibrary.org",
                headers={"User-Agent": "Pereplet-Educational-Library/1.0"},
                timeout=httpx.Timeout(8.0, connect=3.0),
            ) as client:
                application.state.open_library = OpenLibrary(client)
                yield
        finally:
            await engine.dispose()

    application = FastAPI(
        title="Электронная библиотека", version="1.0", lifespan=lifespan
    )

    @application.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Keep the location and reason while omitting submitted passwords and tokens.
        details = [
            {key: err[key] for key in ("loc", "msg", "type")} for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": details})

    application.include_router(auth.router, prefix="/api")
    application.include_router(catalog.router, prefix="/api")
    application.include_router(books.router, prefix="/api")
    application.include_router(favorites.router, prefix="/api")
    application.include_router(reviews.router, prefix="/api")
    application.include_router(recommendations.router, prefix="/api")
    application.include_router(open_library.router)
    return application


app = create_app()
