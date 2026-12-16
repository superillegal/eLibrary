"""Run the browser suite's API with a fresh SQLite database."""

import re
import secrets
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn

from app.api.open_library import get_open_library
from app.core.config import Settings
from app.main import create_app
from app.services.open_library import OpenLibrary


def external_response(request: httpx.Request) -> httpx.Response:
    # Each test searches for its own numbered voyage so readers can run in parallel.
    author_key = "/authors/OL52A"
    author = "R. Maple"
    if request.url.path == author_key + ".json":
        return httpx.Response(200, json={"name": author, "birth_date": "1970"})
    if request.url.path == "/search.json":
        title = request.url.params.get("title", "")
        match = re.fullmatch(r"Voyage ([0-9]+)", title)
        docs = []
        if match:
            docs.append(
                {
                    "key": f"/works/OL{match[1]}W",
                    "title": title,
                    "author_name": [author],
                }
            )
        return httpx.Response(200, json={"docs": docs, "numFound": len(docs)})
    work = re.fullmatch(r"/works/OL([0-9]+)W\.json", request.url.path)
    if work:
        return httpx.Response(
            200,
            json={
                "title": f"Voyage {work[1]}",
                "authors": [{"author": {"key": author_key}}],
                "first_publish_year": 2010,
            },
        )
    return httpx.Response(404)


async def test_open_library() -> AsyncIterator[OpenLibrary]:
    async with httpx.AsyncClient(
        base_url="https://openlibrary.org",
        transport=httpx.MockTransport(external_response),
    ) as client:
        yield OpenLibrary(client, interval=0)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="library-browser-") as directory:
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{Path(directory) / 'library.sqlite3'}",
            jwt_secret=secrets.token_hex(32),
        )
        app = create_app(settings)
        app.dependency_overrides[get_open_library] = test_open_library
        uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]))
