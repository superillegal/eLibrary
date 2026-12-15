"""End-to-end scenario using a real Uvicorn process and a temporary SQLite file."""

import os
import re
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest


PROJECT_DIR = Path(__file__).resolve().parents[1]


@contextmanager
def serve_library(directory: Path) -> Iterator[httpx.Client]:
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite+aiosqlite:///{directory / 'e2e.sqlite3'}",
        "JWT_SECRET": "",  # Exercise the persistent, auto-generated key on restart.
        "ACCESS_MINUTES": "15",
        "REFRESH_DAYS": "7",
    }
    log_path = directory / "uvicorn.log"
    # Let the OS choose the port and read Uvicorn's address after startup.
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
                "--no-use-colors",
            ],
            cwd=PROJECT_DIR,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and process.poll() is None:
                match = re.search(
                    r"Uvicorn running on (http://127\.0\.0\.1:\d+)",
                    log_path.read_text(),
                )
                if match is not None:
                    break
                time.sleep(0.05)
            else:
                pytest.fail(f"Uvicorn failed to start.\n{log_path.read_text()}")
            with httpx.Client(base_url=match[1], trust_env=False) as client:
                yield client
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def created(response: httpx.Response) -> int:
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_reader_journey_survives_restart(tmp_path: Path) -> None:
    credentials = {"username": "reader", "password": "winter-reading-2026"}
    with serve_library(tmp_path) as client:
        user_id = created(
            client.post(
                "/api/auth/register",
                json={
                    **credentials,
                    "first_name": "Дарья",
                    "last_name": "Смирнова",
                },
            )
        )
        login = client.post("/api/auth/login", json=credentials)
        assert login.status_code == 200
        assert login.json()["refresh_token"]
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        client.headers.update(headers)

        author = created(
            client.post(
                "/api/authors", json={"full_name": "Антон Чехов", "birth_year": 1860}
            )
        )
        category = created(client.post("/api/categories", json={"name": "Рассказы"}))
        common_fields = {"category_id": category, "author_id": author}
        book = created(
            client.post(
                "/api/books",
                json={
                    **common_fields,
                    "title": "Каштанка",
                    "description": "Рассказ о собаке.",
                    "publication_year": 1887,
                },
            )
        )
        candidate = created(
            client.post(
                "/api/books",
                json={
                    **common_fields,
                    "title": "Хамелеон",
                    "description": "Сатирический рассказ.",
                    "publication_year": 1884,
                },
            )
        )

        search = client.get("/api/books", params={"search": "каштан"})
        assert [row["id"] for row in search.json()] == [book]
        entry = created(client.post("/api/favorites", json={"book_id": book}))
        change = client.patch(
            f"/api/favorites/{entry}", json={"reading_status": "completed"}
        )
        assert change.json()["reading_status"] == "completed"
        review = client.put(
            f"/api/books/{book}/review", json={"rating": 5, "text": "Перечитаю"}
        )
        assert review.status_code == 200
        assert review.json()["user_id"] == user_id
        ranked = client.get("/api/recommendations").json()
        assert [(row["id"], row["score"]) for row in ranked] == [(candidate, 2)]
        assert ranked[0]["relevance"] > 0
        assert any("Каштанка" in reason for reason in ranked[0]["reasons"])
        assert client.get(f"/api/books/{candidate}").json()["title"] == "Хамелеон"

    with serve_library(tmp_path) as client:
        client.headers.update(headers)
        assert client.get("/api/auth/me").json()["id"] == user_id
        favorites = client.get(
            "/api/favorites", params={"reading_status": "completed"}
        ).json()
        assert [(row["id"], row["book_id"]) for row in favorites] == [(entry, book)]
        detail = client.get(f"/api/books/{book}").json()
        assert detail["reviews"] == [review.json()]
        assert detail["average_rating"] == 5
        assert client.get("/api/recommendations").json() == ranked
