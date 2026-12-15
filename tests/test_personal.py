import asyncio

import pytest
import pytest_asyncio
from httpx import AsyncClient, Response

pytestmark = pytest.mark.asyncio

Headers = dict[str, str]


def resource_id(response: Response) -> int:
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def make_author(client: AsyncClient, headers: Headers, name: str) -> int:
    return resource_id(
        await client.post(
            "/api/authors",
            json={"full_name": name, "birth_year": 1901},
            headers=headers,
        )
    )


async def make_category(client: AsyncClient, headers: Headers, name: str) -> int:
    return resource_id(
        await client.post("/api/categories", json={"name": name}, headers=headers)
    )


async def make_book(
    client: AsyncClient, headers: Headers, title: str, author: int, category: int
) -> int:
    data = {
        "title": title,
        "description": "Описание",
        "publication_year": 2010,
        "author_id": author,
        "category_id": category,
    }
    return resource_id(await client.post("/api/books", json=data, headers=headers))


@pytest_asyncio.fixture
async def book_id(client: AsyncClient, headers: Headers) -> int:
    author = await make_author(client, headers, "Иван Крылов")
    category = await make_category(client, headers, "Басни")
    return await make_book(client, headers, "Ворона и Лисица", author, category)


@pytest_asyncio.fixture
async def other_headers(client: AsyncClient) -> Headers:
    credentials = {"username": "second_reader", "password": "open-book-123"}
    result = await client.post(
        "/api/auth/register",
        json={
            **credentials,
            "first_name": "Анна",
            "last_name": "Петрова",
        },
    )
    assert result.status_code == 201, result.text
    login = await client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


async def test_favorite_ownership_and_status(
    client: AsyncClient, headers: Headers, other_headers: Headers, book_id: int
) -> None:
    data = {"book_id": book_id}
    results = await asyncio.gather(
        *[client.post("/api/favorites", headers=headers, json=data) for _ in range(2)]
    )
    assert sorted(result.status_code for result in results) == [201, 409]
    favorite = next(result.json() for result in results if result.status_code == 201)
    path = f"/api/favorites/{favorite['id']}"
    assert favorite["reading_status"] == "not_started"
    assert favorite["book"]["id"] == book_id

    assert (await client.get("/api/favorites", headers=other_headers)).json() == []
    change = {"reading_status": "reading"}
    assert (
        await client.patch(path, json=change, headers=other_headers)
    ).status_code == 403
    assert (await client.delete(path, headers=other_headers)).status_code == 403
    updated = await client.patch(path, json=change, headers=headers)
    assert updated.json()["reading_status"] == "reading"

    for status, expected in [("reading", [book_id]), ("completed", [])]:
        response = await client.get(
            "/api/favorites", params={"reading_status": status}, headers=headers
        )
        assert [row["book_id"] for row in response.json()] == expected
    assert (await client.get("/api/favorites?offset=1", headers=headers)).json() == []

    # Removing a favorite does not remove another reader's entry for the same book.
    other_entry = await client.post("/api/favorites", headers=other_headers, json=data)
    assert other_entry.status_code == 201
    assert (await client.delete(path, headers=headers)).status_code == 204
    assert (await client.delete(path, headers=headers)).status_code == 404
    assert (await client.patch(path, headers=headers, json=change)).status_code == 404
    remaining = (await client.get("/api/favorites", headers=other_headers)).json()
    assert [row["id"] for row in remaining] == [other_entry.json()["id"]]


async def test_lookup_favorite_by_book(
    client: AsyncClient, headers: Headers, other_headers: Headers, book_id: int
) -> None:
    book = (await client.get(f"/api/books/{book_id}")).json()
    other_book = await make_book(
        client, headers, "Вторая книга", book["author_id"], book["category_id"]
    )
    for key in (book_id, other_book):
        assert (
            await client.post("/api/favorites", headers=headers, json={"book_id": key})
        ).status_code == 201
    url = f"/api/favorites?book_id={other_book}&limit=1"
    result = (await client.get(url, headers=headers)).json()
    assert [entry["book_id"] for entry in result] == [other_book]
    assert (await client.get(url, headers=other_headers)).json() == []
    assert (
        await client.get(f"{url}&reading_status=completed", headers=headers)
    ).json() == []


async def test_reviews_ratings_and_cascade(
    client: AsyncClient, headers: Headers, other_headers: Headers, book_id: int
) -> None:
    path = f"/api/books/{book_id}"
    assert (await client.get(path)).json()["average_rating"] is None
    review_path = f"{path}/review"
    first = await client.put(
        review_path, json={"rating": 2, "text": "Перечитаю"}, headers=headers
    )
    assert first.status_code == 200
    changes = {"rating": 4, "text": "  Перечитал  "}
    updated = (await client.put(review_path, json=changes, headers=headers)).json()
    assert updated["id"] == first.json()["id"]
    assert updated["text"] == "Перечитал"
    another = await client.put(
        review_path, json={"rating": 5, "text": "Отлично"}, headers=other_headers
    )
    assert another.status_code == 200
    assert updated["id"] != another.json()["id"]
    reviews = [updated, another.json()]
    assert (await client.get(f"{path}/reviews")).json() == reviews
    assert (await client.get(f"{path}/reviews?offset=1&limit=1")).json() == reviews[1:]
    detail = (await client.get(path)).json()
    assert detail["reviews"] == reviews
    assert detail["average_rating"] == 4.5
    listing = (await client.get("/api/books")).json()
    assert listing[0]["average_rating"] == 4.5

    await client.post("/api/favorites", json={"book_id": book_id}, headers=headers)
    assert (await client.delete(path, headers=headers)).status_code == 204
    assert (await client.get("/api/favorites", headers=headers)).json() == []
    assert (await client.get(f"{path}/reviews")).status_code == 404
    assert (
        await client.put(review_path, json=changes, headers=headers)
    ).status_code == 404


async def test_recommendations_order_and_exclusions(
    client: AsyncClient, headers: Headers, other_headers: Headers
) -> None:
    first_author = await make_author(client, headers, "Борис")
    second_author = await make_author(client, headers, "Галина")
    fantasy = await make_category(client, headers, "Фэнтези")
    classics = await make_category(client, headers, "Классика")
    read = await make_book(client, headers, "Прочитано", first_author, fantasy)
    author_match = await make_book(
        client, headers, "Совпадает автор", first_author, classics
    )
    category_match = await make_book(
        client, headers, "Совпадает категория", second_author, fantasy
    )
    both_match = await make_book(client, headers, "Оба признака", first_author, fantasy)
    await make_book(client, headers, "Без совпадений", second_author, classics)
    assert (await client.get("/api/recommendations", headers=headers)).json() == []

    favorite = await client.post(
        "/api/favorites", headers=headers, json={"book_id": read}
    )
    path = f"/api/favorites/{resource_id(favorite)}"
    await client.patch(path, headers=headers, json={"reading_status": "reading"})
    assert (await client.get("/api/recommendations", headers=headers)).json() == []
    await client.patch(path, headers=headers, json={"reading_status": "completed"})
    # A book in favorites remains eligible until the reader marks it completed.
    await client.post("/api/favorites", headers=headers, json={"book_id": both_match})
    rows = (await client.get("/api/recommendations", headers=headers)).json()
    assert [(row["id"], row["score"]) for row in rows] == [
        (both_match, 2),
        (author_match, 1),
        (category_match, 1),
    ]
    page = await client.get("/api/recommendations?limit=1&offset=1", headers=headers)
    assert page.json() == rows[1:2]
    assert (
        await client.get("/api/recommendations", headers=other_headers)
    ).json() == []

    second_read = await client.post(
        "/api/favorites", headers=headers, json={"book_id": author_match}
    )
    await client.patch(
        f"/api/favorites/{resource_id(second_read)}",
        headers=headers,
        json={"reading_status": "completed"},
    )
    ranked = (await client.get("/api/recommendations", headers=headers)).json()
    assert (ranked[0]["id"], ranked[0]["score"]) == (both_match, 3)


async def test_personal_validation_and_missing_book(
    client: AsyncClient, headers: Headers
) -> None:
    missing = await client.post(
        "/api/favorites", json={"book_id": 999999}, headers=headers
    )
    assert missing.status_code == 404
    invalid_payloads = [
        ("POST", "/api/favorites", {"book_id": 0}),
        ("POST", "/api/favorites", {"book_id": 2**63}),
        ("POST", "/api/favorites", {"book_id": 1, "user_id": 2}),
        ("PATCH", "/api/favorites/1", {"reading_status": "unknown"}),
        ("PATCH", "/api/favorites/0", {"reading_status": "reading"}),
        ("PUT", "/api/books/1/review", {"rating": 0, "text": "Ниже границы"}),
        ("PUT", "/api/books/1/review", {"rating": 6, "text": "Выше границы"}),
        ("PUT", "/api/books/1/review", {"rating": True, "text": "Ошибка типа"}),
        ("PUT", "/api/books/1/review", {"rating": 3, "text": "  "}),
    ]
    for method, path, body in invalid_payloads:
        response = await client.request(method, path, headers=headers, json=body)
        assert response.status_code == 422, path
    for path in [
        "/api/favorites?limit=101",
        "/api/favorites?book_id=0",
        "/api/favorites?reading_status=wrong",
        f"/api/books/{2**63}/reviews",
        f"/api/favorites?offset={2**63}",
        "/api/recommendations?offset=-1",
        "/api/books/1/reviews?limit=0",
    ]:
        assert (await client.get(path, headers=headers)).status_code == 422


async def test_personal_endpoints_require_login(client: AsyncClient) -> None:
    for method, path, payload in [
        ("POST", "/api/favorites", {"book_id": 1}),
        ("GET", "/api/favorites", None),
        ("PATCH", "/api/favorites/1", {"reading_status": "reading"}),
        ("DELETE", "/api/favorites/1", None),
        ("PUT", "/api/books/1/review", {"rating": 1, "text": "Текст"}),
        ("GET", "/api/recommendations", None),
    ]:
        assert (await client.request(method, path, json=payload)).status_code == 401, (
            path
        )


async def test_concurrent_reviews_keep_one_record(
    client: AsyncClient, headers: Headers, book_id: int
) -> None:
    path = f"/api/books/{book_id}"
    results = await asyncio.gather(
        *[
            client.put(
                f"{path}/review",
                json={"rating": score, "text": f"Оценка {score}"},
                headers=headers,
            )
            for score in [1, 5]
        ]
    )
    assert all(result.status_code == 200 for result in results)
    assert results[0].json()["id"] == results[1].json()["id"]
    saved = (await client.get(f"{path}/reviews")).json()
    assert len(saved) == 1
    assert saved[0] in [result.json() for result in results]
    assert (await client.get(path)).json()["average_rating"] == saved[0]["rating"]
