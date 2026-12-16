import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI

from app.api.open_library import get_open_library
from app.models import Category
from app.services.open_library import OpenLibrary


SEARCH = "/open-library/search"
IMPORT = "/open-library/import/OL1W"
WORK = "/works/OL1W.json"
AUTHOR = "/authors/OL2A.json"
COVER = "https://covers.openlibrary.org/b/id/145-L.jpg"


@dataclass
class ExternalAPI:
    """Transport for the three official endpoints, including failure responses."""

    responses: dict[str, httpx.Response | Exception] = field(default_factory=dict)
    requests: list[httpx.Request] = field(default_factory=list)

    def send(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "openlibrary.org"
        assert request.method == "GET"
        self.requests.append(request)
        result = self.responses[request.url.path]
        if isinstance(result, Exception):
            raise result
        return result

    def work(self, **changes: object) -> None:
        data = {
            "key": "/works/OL1W",
            "title": "North",
            "authors": [{"author": {"key": "/authors/OL2A"}}],
            "first_publish_date": "March 1900",
            "subjects": ["Travel", "Memoirs"],
            "description": {"type": "/type/text", "value": "A voyage."},
            "covers": [145],
            **changes,
        }
        self.responses["/search.json"] = httpx.Response(200, json={"docs": []})
        self.responses[WORK] = httpx.Response(200, json=data)
        self.responses[AUTHOR] = httpx.Response(
            200, json={"name": "Jane North", "birth_date": "6 June 1875"}
        )


@pytest.fixture
async def upstream(application: FastAPI) -> AsyncIterator[ExternalAPI]:
    external = ExternalAPI()
    async with httpx.AsyncClient(
        base_url="https://openlibrary.org", transport=httpx.MockTransport(external.send)
    ) as http:
        service = OpenLibrary(http, interval=0)
        application.dependency_overrides[get_open_library] = lambda: service
        yield external
        del application.dependency_overrides[get_open_library]


@pytest.mark.parametrize(
    "lookup",
    [{"title": "North"}, {"author": "Jane"}, {"title": "North", "author": "Jane"}],
)
async def test_public_search(
    client: httpx.AsyncClient, upstream: ExternalAPI, lookup: dict[str, str]
) -> None:
    upstream.responses["/search.json"] = httpx.Response(
        200,
        json={
            "numFound": 7,
            "docs": [
                {
                    "key": "/works/OL1W",
                    "title": "North",
                    "author_name": ["Jane North"],
                    "first_publish_year": 1900,
                    "cover_i": 145,
                },
                {"key": "/works/OL3W", "title": "Untitled notes"},
            ],
        },
    )
    response = await client.get(SEARCH, params={**lookup, "page": 2, "limit": 2})
    assert response.status_code == 200
    assert response.json() == {
        "page": 2,
        "limit": 2,
        "total": 7,
        "items": [
            {
                "work_id": "OL1W",
                "local_book_id": None,
                "title": "North",
                "authors": ["Jane North"],
                "first_publish_year": 1900,
                "cover_url": COVER,
            },
            {
                "work_id": "OL3W",
                "local_book_id": None,
                "title": "Untitled notes",
                "authors": [],
                "first_publish_year": None,
                "cover_url": None,
            },
        ],
    }
    query = upstream.requests[0].url.params
    assert {key: query[key] for key in lookup} == lookup
    assert query["page"] == query["limit"] == "2"


async def test_public_search_reflects_import_deletion_and_reimport(
    client: httpx.AsyncClient, headers: dict[str, str], upstream: ExternalAPI
) -> None:
    upstream.work()
    upstream.responses["/search.json"] = httpx.Response(
        200,
        json={
            "numFound": 3,
            "docs": [
                {"key": "/works/OL3W", "title": "North"},
                {"key": "/works/OL1W", "title": "North"},
                {"key": "/works/OL9W", "title": "Outside the requested page"},
            ],
        },
    )

    async def local_ids() -> list[int | None]:
        response = await client.get(SEARCH, params={"title": "North", "limit": 2})
        response.raise_for_status()
        return [item["local_book_id"] for item in response.json()["items"]]

    assert await local_ids() == [None, None]
    saved = await client.post(IMPORT, headers=headers)
    assert saved.status_code == 201
    old_id = saved.json()["id"]
    assert await local_ids() == [None, old_id]
    deleted = await client.delete(f"/api/books/{old_id}", headers=headers)
    assert deleted.status_code == 204
    assert await local_ids() == [None, None]

    replacement = await client.post(IMPORT, headers=headers)
    assert replacement.status_code == 201
    new_id = replacement.json()["id"]
    assert new_id > old_id
    assert await local_ids() == [None, new_id]
    assert (await client.get(f"/api/books/{old_id}")).status_code == 404


@pytest.mark.parametrize(
    "query",
    [{}, {"title": "  "}, {"author": "a", "page": 0}, {"title": "a", "limit": 101}],
)
async def test_invalid_queries_skip_external_http(
    client: httpx.AsyncClient, upstream: ExternalAPI, query: dict[str, object]
) -> None:
    assert (await client.get(SEARCH, params=query)).status_code == 422
    assert not upstream.requests


async def test_search_displays_only_supported_calendar_years(
    client: httpx.AsyncClient, upstream: ExternalAPI
) -> None:
    years = [
        ("1", 1),
        ("AD 42", 42),
        ("c. 65", 65),
        ("6 June 73", 73),
        ("973", 973),
        ("September 6, 973", 973),
        ("9999", 9999),
        ("1875-06-06", 1875),
        ("1000 BCE", None),
        ("44 B.C.", None),
        ("B.C.E. 1000", None),
        ("45 before the Common Era", None),
        ("-1000", None),
        ("- 1000", None),
        ("−0973-06-06", None),
        (0, None),
        ("10000", None),
        ("June 6", None),
    ]
    docs = [
        {"key": f"/works/OL{i}W", "title": "North", "first_publish_year": value}
        for i, (value, _) in enumerate(years, 1)
    ]
    upstream.responses["/search.json"] = httpx.Response(
        200, json={"docs": docs, "numFound": len(docs)}
    )
    response = await client.get(SEARCH, params={"title": "North"})
    assert response.status_code == 200
    assert [item["first_publish_year"] for item in response.json()["items"]] == [
        expected for _, expected in years
    ]


async def test_import_uses_historical_dates_to_match_namesakes(
    client: httpx.AsyncClient, headers: dict[str, str], upstream: ExternalAPI
) -> None:
    authors = {}
    for year in (1973, 973):
        author = await client.post(
            "/api/authors",
            json={"full_name": "Jane North", "birth_year": year},
            headers=headers,
        )
        assert author.status_code == 201
        authors[year] = author.json()["id"]
    upstream.work(first_publish_date="September 6, 998")
    upstream.responses[AUTHOR] = httpx.Response(
        200, json={"name": "Jane North", "birth_date": "973"}
    )
    response = await client.post(IMPORT, headers=headers)
    assert response.status_code == 201
    assert response.json()["author_id"] == authors[973]
    assert response.json()["publication_year"] == 998


@pytest.mark.parametrize("birth_date", ["1000 BCE", "-1000", 0, "10000"])
async def test_import_rejects_out_of_range_birth_even_with_a_single_namesake(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    upstream: ExternalAPI,
    birth_date: object,
) -> None:
    author = await client.post(
        "/api/authors",
        json={"full_name": "Jane North", "birth_year": 1000},
        headers=headers,
    )
    assert author.status_code == 201
    upstream.work()
    upstream.responses[AUTHOR] = httpx.Response(
        200, json={"name": "Jane North", "birth_date": birth_date}
    )
    assert (await client.post(IMPORT, headers=headers)).status_code == 422
    assert len((await client.get("/api/authors")).json()) == 1
    for resource in ("categories", "books"):
        assert (await client.get(f"/api/{resource}")).json() == []


async def test_import_persists_metadata_and_detects_duplicate(
    client: httpx.AsyncClient, headers: dict[str, str], upstream: ExternalAPI
) -> None:
    assert (await client.post(IMPORT)).status_code == 401
    assert (
        await client.post("/open-library/import/OL1M", headers=headers)
    ).status_code == 422
    assert not upstream.requests
    upstream.work()
    response = await client.post(IMPORT, headers=headers)
    assert response.status_code == 201
    book = response.json()
    assert book["title"] == "North"
    assert book["description"] == "A voyage."
    assert book["publication_year"] == 1900
    assert book["open_library_id"] == "OL1W"
    assert book["cover_url"] == COVER
    detail = (await client.get(f"/api/books/{book['id']}")).json()
    assert detail["open_library_id"] == "OL1W"
    author = (await client.get(f"/api/authors/{book['author_id']}")).json()
    assert (author["full_name"], author["birth_year"]) == ("Jane North", 1875)
    assert author["categories"] == [{"id": book["category_id"], "name": "Travel"}]

    count = len(upstream.requests)
    duplicate = await client.post(IMPORT, headers=headers)
    assert duplicate.status_code == 409
    assert duplicate.headers["Location"] == f"/api/books/{book['id']}"
    assert len(upstream.requests) == count
    assert len((await client.get("/api/books")).json()) == 1


async def test_import_strips_whitespace_at_truncation_boundary(
    client: httpx.AsyncClient, headers: dict[str, str], upstream: ExternalAPI
) -> None:
    subject = "А" * 99
    description = "Б" * 9999
    previous = await client.post(
        "/api/categories", json={"name": subject}, headers=headers
    )
    upstream.work(
        subjects=[subject + " ещё"], description=description + "\nПродолжение"
    )
    imported = await client.post(IMPORT, headers=headers)
    imported.raise_for_status()
    assert imported.json()["category_id"] == previous.json()["id"]
    assert imported.json()["description"] == description
    assert len((await client.get("/api/categories")).json()) == 1


async def test_import_after_upgrade_reuses_the_original_category_filter(
    application: FastAPI,
    client: httpx.AsyncClient,
    headers: dict[str, str],
    upstream: ExternalAPI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    monkeypatch.setenv("DATABASE_URL", application.state.settings.database_url)
    await asyncio.to_thread(command.downgrade, config, "0005")
    subject = "М" * 99 + " продолжение темы"
    upstream.work(subjects=[subject])
    first = await client.post(IMPORT, headers=headers)
    first.raise_for_status()
    original_category = first.json()["category_id"]
    # Store the exact boundary value emitted by the importer running at 0005.
    async with application.state.session_factory() as session:
        category = await session.get(Category, original_category)
        category.name = subject[:100]
        await session.commit()

    await asyncio.to_thread(command.upgrade, config, "head")
    upstream.work(key="/works/OL3W", title="South", subjects=[subject])
    upstream.responses["/works/OL3W.json"] = upstream.responses[WORK]
    second = await client.post("/open-library/import/OL3W", headers=headers)
    second.raise_for_status()
    assert second.json()["category_id"] == original_category
    assert (await client.get("/api/categories")).json() == [
        {"id": original_category, "name": subject[:99]}
    ]
    filtered = await client.get("/api/books", params={"category_id": original_category})
    assert [row["id"] for row in filtered.json()] == [
        first.json()["id"],
        second.json()["id"],
    ]


@pytest.mark.parametrize("work_date", [None, "March 1930"])
async def test_import_recovers_year_and_reuses_known_author(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    upstream: ExternalAPI,
    work_date: str | None,
) -> None:
    author = await client.post(
        "/api/authors",
        json={"full_name": "Jane North", "birth_year": 1875},
        headers=headers,
    )
    category = await client.post(
        "/api/categories", json={"name": "Без категории"}, headers=headers
    )
    upstream.work(
        first_publish_date=work_date, subjects=[], covers=[-1], description=None
    )
    upstream.responses[AUTHOR] = httpx.Response(200, json={"name": "Jane North"})
    upstream.responses["/search.json"] = httpx.Response(
        200,
        json={
            "numFound": 1,
            "docs": [
                {"key": "/works/OL1W", "title": "North", "first_publish_year": 1901}
            ],
        },
    )
    response = await client.post(IMPORT, headers=headers)
    assert response.status_code == 201
    book = response.json()
    assert book["cover_url"] is None
    assert book["publication_year"] == 1901
    assert book["description"].strip()
    assert book["author_id"] == author.json()["id"]
    assert book["category_id"] == category.json()["id"]
    (index_request,) = [r for r in upstream.requests if r.url.path == "/search.json"]
    assert index_request.url.params["q"] == "key:/works/OL1W"


@pytest.mark.parametrize("local_birth_years", [[], [1875, 1895]])
async def test_unknown_birth_year_never_invents_or_guesses_author(
    client: httpx.AsyncClient,
    upstream: ExternalAPI,
    headers: dict[str, str],
    local_birth_years: list[int],
) -> None:
    for year in local_birth_years:
        response = await client.post(
            "/api/authors",
            json={"full_name": "Jane North", "birth_year": year},
            headers=headers,
        )
        assert response.status_code == 201
    upstream.work()
    upstream.responses[AUTHOR] = httpx.Response(200, json={"name": "Jane North"})
    assert (await client.post(IMPORT, headers=headers)).status_code == 422
    assert len((await client.get("/api/authors")).json()) == len(local_birth_years)
    assert (await client.get("/api/categories")).json() == []


@pytest.mark.parametrize(
    "work_changes",
    [
        {"title": ""},
        {"authors": []},
        {"first_publish_date": None},
        {"first_publish_date": "1000 BCE"},
        {"first_publish_date": "-0973"},
    ],
)
async def test_incomplete_works_do_not_pollute_catalog(
    client: httpx.AsyncClient,
    upstream: ExternalAPI,
    headers: dict[str, str],
    work_changes: dict[str, object],
) -> None:
    upstream.work(**work_changes)
    upstream.responses["/search.json"] = httpx.Response(
        200,
        json={
            "numFound": 1,
            "docs": [{"key": "/works/OL9999W", "first_publish_year": 1900}],
        },
    )
    assert (await client.post(IMPORT, headers=headers)).status_code == 422
    for resource in ("authors", "categories", "books"):
        assert (await client.get(f"/api/{resource}")).json() == []


async def test_concurrent_imports_keep_single_record(
    client: httpx.AsyncClient, upstream: ExternalAPI, headers: dict[str, str]
) -> None:
    upstream.work()
    results = await asyncio.gather(
        client.post(IMPORT, headers=headers), client.post(IMPORT, headers=headers)
    )
    assert sorted(response.status_code for response in results) == [201, 409]
    created, duplicate = sorted(results, key=lambda response: response.status_code)
    assert duplicate.headers["Location"] == f"/api/books/{created.json()['id']}"
    for resource in ("books", "categories", "authors"):
        assert len((await client.get(f"/api/{resource}")).json()) == 1


async def test_edition_conflict_rolls_back_new_category(
    client: httpx.AsyncClient, upstream: ExternalAPI, headers: dict[str, str]
) -> None:
    author = (
        await client.post(
            "/api/authors",
            headers=headers,
            json={"full_name": "Jane North", "birth_year": 1875},
        )
    ).json()
    category = (
        await client.post(
            "/api/categories", headers=headers, json={"name": "Hand-picked"}
        )
    ).json()
    book = await client.post(
        "/api/books",
        headers=headers,
        json={
            "title": "North",
            "description": "Entered by a reader.",
            "author_id": author["id"],
            "category_id": category["id"],
            "publication_year": 1900,
        },
    )
    assert book.status_code == 201
    upstream.work()
    assert (await client.post(IMPORT, headers=headers)).status_code == 409
    assert (await client.get("/api/categories")).json() == [category]
    stored = (await client.get(f"/api/books/{book.json()['id']}")).json()
    assert stored["open_library_id"] is None
    assert stored["description"] == "Entered by a reader."


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx.ReadTimeout("too slow"), 504),
        (httpx.ConnectError("unreachable"), 502),
        (httpx.Response(503), 502),
        (httpx.Response(200, content=b"not json"), 502),
        (httpx.Response(200, json=[]), 502),
        (httpx.Response(200, json={"docs": "invalid"}), 502),
    ],
)
async def test_external_failures_leave_local_api_available(
    client: httpx.AsyncClient,
    upstream: ExternalAPI,
    response: httpx.Response | Exception,
    expected: int,
) -> None:
    upstream.responses["/search.json"] = response
    assert (await client.get(SEARCH, params={"title": "North"})).status_code == expected
    assert (await client.get("/api/books")).status_code == 200


async def test_missing_work(
    client: httpx.AsyncClient, headers: dict[str, str], upstream: ExternalAPI
) -> None:
    upstream.responses[WORK] = httpx.Response(404)
    assert (await client.post(IMPORT, headers=headers)).status_code == 404


async def test_rate_limit_blocks_subsequent_external_calls(
    client: httpx.AsyncClient, upstream: ExternalAPI
) -> None:
    upstream.responses["/search.json"] = httpx.Response(
        429, headers={"Retry-After": "5"}
    )
    for _ in range(2):
        response = await client.get(SEARCH, params={"author": "Jane"})
        assert response.status_code == 429
        assert int(response.headers["Retry-After"]) > 0
    assert len(upstream.requests) == 1


async def test_parallel_search_requests_are_spaced(
    application: FastAPI, client: httpx.AsyncClient
) -> None:
    starts: list[float] = []

    def respond(request: httpx.Request) -> httpx.Response:
        starts.append(monotonic())
        return httpx.Response(200, json={"numFound": 0, "docs": []})

    async with httpx.AsyncClient(
        base_url="https://openlibrary.org", transport=httpx.MockTransport(respond)
    ) as http:
        service = OpenLibrary(http, interval=0.03)
        application.dependency_overrides[get_open_library] = lambda: service
        calls = [client.get(SEARCH, params={"title": "North"}) for _ in range(3)]
        assert all(
            response.status_code == 200 for response in await asyncio.gather(*calls)
        )
        assert len(starts) == 3
        assert all(right - left >= 0.025 for left, right in zip(starts, starts[1:]))


@pytest.mark.parametrize(
    ("response", "error"),
    [(httpx.Response(503), 502), (httpx.ReadTimeout("index unavailable"), 504)],
)
async def test_import_uses_work_year_when_search_index_fails(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    upstream: ExternalAPI,
    response: httpx.Response | Exception,
    error: int,
) -> None:
    upstream.work(first_publish_date=None)
    upstream.responses["/search.json"] = response
    assert (await client.post(IMPORT, headers=headers)).status_code == error
    upstream.work(first_publish_date="March 1900")
    upstream.responses["/search.json"] = response
    created = await client.post(IMPORT, headers=headers)
    assert created.status_code == 201
    assert created.json()["publication_year"] == 1900


async def test_slow_search_does_not_hold_start_gate() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def transport(request: httpx.Request) -> httpx.Response:
        if request.url.params["title"] == "Slow":
            started.set()
            await release.wait()
        return httpx.Response(200, json={"docs": [], "numFound": 0})

    async with httpx.AsyncClient(
        base_url="https://openlibrary.org", transport=httpx.MockTransport(transport)
    ) as http:
        service = OpenLibrary(http, interval=0.01)
        slow = asyncio.create_task(
            service.search(title="Slow", author=None, page=1, limit=1)
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=1)
            fast = await asyncio.wait_for(
                service.search(title="Fast", author=None, page=1, limit=1), timeout=1
            )
            assert fast.items == []
            assert not slow.done()
        finally:
            release.set()
            await slow
