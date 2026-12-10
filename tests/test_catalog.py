from typing import Any

import pytest
from httpx import AsyncClient


async def create(
    client: AsyncClient, headers: dict[str, str], resource: str, data: dict[str, Any]
) -> dict[str, Any]:
    response = await client.post(f"/api/{resource}", json=data, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.parametrize(
    ("resource", "original", "edit", "additional", "invalid"),
    [
        (
            "authors",
            {"full_name": "Mary Shelley", "birth_year": 1797},
            {"full_name": "Mary W. Shelley"},
            {"full_name": "Jane Austen", "birth_year": 1775},
            {"birth_year": 10000},
        ),
        (
            "categories",
            {"name": "Horror"},
            {"name": "Gothic horror"},
            {"name": "Classics"},
            {"name": "   "},
        ),
    ],
)
async def test_catalog_crud(
    client: AsyncClient,
    headers: dict[str, str],
    resource: str,
    original: dict[str, Any],
    edit: dict[str, Any],
    additional: dict[str, Any],
    invalid: dict[str, Any],
) -> None:
    base = f"/api/{resource}"
    assert (await client.get(base)).json() == []
    first = await create(client, headers, resource, original)
    second = await create(client, headers, resource, additional)
    path = f"{base}/{first['id']}"
    assert (await client.get(path)).json() == first
    page = await client.get(base, params={"offset": 1, "limit": 1})
    assert page.json() == [second]
    assert (await client.post(base, json=original, headers=headers)).status_code == 409
    updated = await client.patch(path, json=edit, headers=headers)
    assert updated.status_code == 200
    assert updated.json() == {**first, **edit}
    duplicate = await client.patch(path, json=additional, headers=headers)
    assert duplicate.status_code == 409
    assert (await client.get(path)).json() == updated.json()

    for body in (invalid, {}, {next(iter(edit)): None}, {"unexpected": True}):
        response = await client.patch(path, json=body, headers=headers)
        assert response.status_code == 422
    for bad_page in ({"offset": -1}, {"limit": 0}, {"limit": 101}):
        assert (await client.get(base, params=bad_page)).status_code == 422
    assert (await client.post(base, json=original)).status_code == 401
    assert (await client.patch(path, json=edit)).status_code == 401
    assert (await client.delete(path)).status_code == 401
    removed = await client.delete(path, headers=headers)
    assert removed.status_code == 204 and removed.content == b""
    assert (await client.get(path)).status_code == 404
    assert (await client.patch(path, json=edit, headers=headers)).status_code == 404
    assert (await client.delete(path, headers=headers)).status_code == 404


async def test_book_queries_and_relations(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    author = await create(
        client, headers, "authors", {"full_name": "Автор А", "birth_year": 1900}
    )
    other = await create(
        client, headers, "authors", {"full_name": "Автор Б", "birth_year": 1901}
    )
    prose = await create(client, headers, "categories", {"name": "Проза"})
    verse = await create(client, headers, "categories", {"name": "Поэзия"})
    data = {
        "title": "Сон 100%_правда",
        "author_id": author["id"],
        "category_id": prose["id"],
        "publication_year": 1920,
        "description": "Сборник произведений",
    }
    one = await create(client, headers, "books", data)
    two = await create(client, headers, "books", {**data, "title": "Сон в лесу"})
    three = await create(
        client,
        headers,
        "books",
        {
            **data,
            "title": "Письма",
            "author_id": other["id"],
            "publication_year": 1921,
            "category_id": verse["id"],
        },
    )
    path = f"/api/books/{one['id']}"
    assert (await client.get(path)).json() == {
        **one,
        "average_rating": None,
        "reviews": [],
    }

    for params, expected in [
        ({"search": "сОн"}, [one, two]),
        ({"search": "%_"}, [one]),
        ({"search": "' OR 1=1 --"}, []),
        ({"author_id": other["id"]}, [three]),
        ({"category_id": verse["id"]}, [three]),
        ({"publication_year": 1921}, [three]),
        ({"publication_year": 1921, "author_id": author["id"]}, []),
        ({"offset": 1, "limit": 1}, [two]),
        ({"offset": 200}, []),
    ]:
        page = await client.get("/api/books", params=params)
        assert page.status_code == 200
        assert page.json() == [{**book, "average_rating": None} for book in expected]
    assert (await client.get(f"/api/authors/{author['id']}")).json()["categories"] == [
        prose
    ]
    for resource, identifier in (
        ("authors", author["id"]),
        ("categories", prose["id"]),
    ):
        response = await client.delete(f"/api/{resource}/{identifier}", headers=headers)
        assert response.status_code == 409

    review = await client.put(
        f"{path}/review", json={"rating": 4, "text": "Отзыв"}, headers=headers
    )
    assert review.status_code == 200
    detail = (await client.get(path)).json()
    assert detail["reviews"] == [review.json()] and detail["average_rating"] == 4.0
    assert (await client.get("/api/books", params={"limit": 1})).json()[0][
        "average_rating"
    ] == 4.0

    edit = {"title": "Стихи", "author_id": other["id"], "category_id": verse["id"]}
    changed = await client.patch(path, json=edit, headers=headers)
    assert changed.status_code == 200 and changed.json() == {**one, **edit}
    conflict = await client.patch(
        path, json={"title": "Письма", "publication_year": 1921}, headers=headers
    )
    assert conflict.status_code == 409
    assert (await client.get(path)).json()["title"] == "Стихи"

    favorite = await client.post(
        "/api/favorites", json={"book_id": one["id"]}, headers=headers
    )
    assert favorite.status_code == 201
    removed = await client.delete(path, headers=headers)
    assert removed.status_code == 204 and removed.content == b""
    assert (await client.get("/api/favorites", headers=headers)).json() == []
    assert (await client.get(f"{path}/reviews")).status_code == 404
    assert (await client.get(path)).status_code == 404
    assert (await client.delete(path, headers=headers)).status_code == 404
    assert (await client.patch(path, json=edit, headers=headers)).status_code == 404


async def test_book_validation(client: AsyncClient, headers: dict[str, str]) -> None:
    author = await create(
        client, headers, "authors", {"full_name": "A", "birth_year": 1}
    )
    category = await create(client, headers, "categories", {"name": "C"})
    body = {
        "title": "B",
        "author_id": author["id"],
        "category_id": category["id"],
        "description": "D",
        "publication_year": 9999,
    }
    book = await create(client, headers, "books", body)
    path = f"/api/books/{book['id']}"
    assert (await client.post("/api/books", json=body)).status_code == 401
    assert (await client.patch(path, json={"title": "T"})).status_code == 401
    assert (await client.delete(path)).status_code == 401
    assert (
        await client.post("/api/books", json=body, headers=headers)
    ).status_code == 409
    for change in ({"author_id": 999}, {"category_id": 999}):
        assert (
            await client.post("/api/books", json={**body, **change}, headers=headers)
        ).status_code == 404
        assert (
            await client.patch(path, json=change, headers=headers)
        ).status_code == 404
    for invalid in (
        {"title": "   "},
        {"publication_year": 0},
        {"description": ""},
        {"author_id": True},
        {"title": None},
        {"unknown": "invalid"},
    ):
        assert (
            await client.patch(path, json=invalid, headers=headers)
        ).status_code == 422
    for params in (
        {"search": ""},
        {"limit": 101},
        {"author_id": 0},
        {"publication_year": -1},
    ):
        assert (await client.get("/api/books", params=params)).status_code == 422


async def test_sqlite_integer_overflow_is_rejected(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    too_large = 2**63
    for resource in ("authors", "categories", "books"):
        assert (await client.get(f"/api/{resource}/{too_large}")).status_code == 422
        assert (
            await client.get(f"/api/{resource}", params={"offset": too_large})
        ).status_code == 422
    for field in ("author_id", "category_id"):
        assert (
            await client.get("/api/books", params={field: too_large})
        ).status_code == 422
        invalid = await client.patch(
            "/api/books/1", json={field: too_large}, headers=headers
        )
        assert invalid.status_code == 422
