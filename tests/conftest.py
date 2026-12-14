from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
async def application(tmp_path: Path) -> AsyncIterator[FastAPI]:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.sqlite3'}",
        jwt_secret="isolated-functional-test-secret-key",
    )
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest.fixture
async def client(application: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://library.test"
    ) as http:
        yield http


@pytest.fixture
async def headers(client: AsyncClient) -> dict[str, str]:
    credentials = {"username": "fixture-reader", "password": "fixture-password"}
    registration = await client.post(
        "/api/auth/register",
        json={**credentials, "first_name": "Иван", "last_name": "Иванов"},
    )
    registration.raise_for_status()
    login = await client.post("/api/auth/login", json=credentials)
    login.raise_for_status()
    return {"Authorization": f"Bearer {login.json()['access_token']}"}
