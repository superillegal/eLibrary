import asyncio

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import update

from app.models import Book, Category


async def make_book(client: AsyncClient, headers: dict[str, str]) -> str:
    author = await client.post(
        "/api/authors", json={"full_name": "Автор", "birth_year": 1910}, headers=headers
    )
    category = await client.post(
        "/api/categories", json={"name": "Проза"}, headers=headers
    )
    data = {
        "title": "Первое название",
        "description": "Первое описание",
        "publication_year": 2000,
        "author_id": author.json()["id"],
        "category_id": category.json()["id"],
    }
    response = await client.post("/api/books", json=data, headers=headers)
    response.raise_for_status()
    return f"/api/books/{response.json()['id']}"


async def test_two_editors_can_save_independent_book_fields(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    path = await make_book(client, headers)
    replies = await asyncio.gather(
        client.patch(
            path,
            json={"title": "Название А", "expected": {"title": "Первое название"}},
            headers=headers,
        ),
        client.patch(
            path,
            json={
                "description": "Описание Б",
                "expected": {"description": "Первое описание"},
            },
            headers=headers,
        ),
    )
    assert [r.status_code for r in replies] == [200, 200]
    book = (await client.get(path)).json()
    assert book["title"] == "Название А" and book["description"] == "Описание Б"


async def test_conflicting_patch_is_atomic_and_can_be_reconciled(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    path = await make_book(client, headers)
    bodies = [
        {
            "title": title,
            "description": desc,
            "expected": {
                "title": "Первое название",
                "description": "Первое описание",
            },
        }
        for title, desc in [("Название А", "Описание А"), ("Название Б", "Описание Б")]
    ]
    replies = await asyncio.gather(
        *(client.patch(path, json=body, headers=headers) for body in bodies)
    )
    assert sorted(r.status_code for r in replies) == [200, 409]
    saved = next(r.json() for r in replies if r.status_code == 200)
    latest = (await client.get(path)).json()
    for field in ("title", "description"):
        assert latest[field] == saved[field]
    revised = {
        "title": "Согласованное название",
        "expected": {"title": latest["title"]},
    }
    assert (await client.patch(path, json=revised, headers=headers)).status_code == 200
    assert (await client.get(path)).json()["description"] == latest["description"]


@pytest.mark.parametrize(
    ("resource", "original", "field"),
    [
        ("authors", {"full_name": "Первый", "birth_year": 1910}, "full_name"),
        ("categories", {"name": "Первая"}, "name"),
    ],
)
async def test_conditional_author_and_category_edits(
    client: AsyncClient,
    headers: dict[str, str],
    resource: str,
    original: dict,
    field: str,
) -> None:
    response = await client.post(f"/api/{resource}", json=original, headers=headers)
    path = f"/api/{resource}/{response.json()['id']}"
    expected = {field: original[field]}
    first = await client.patch(
        path, json={field: "Исправлено", "expected": expected}, headers=headers
    )
    assert first.status_code == 200
    stale = await client.patch(
        path, json={field: "Другая правка", "expected": expected}, headers=headers
    )
    assert stale.status_code == 409
    assert (await client.get(path)).json()[field] == "Исправлено"
    await client.delete(path, headers=headers)
    assert (
        await client.patch(
            path, json={field: "Новое", "expected": expected}, headers=headers
        )
    ).status_code == 404


async def test_validate_original_values_in_conditional_patch(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    path = await make_book(client, headers)
    for body in [
        {"expected": {"title": "Первое название"}},
        {"title": "Новое", "expected": {"description": "Первое описание"}},
        {"title": "Новое", "expected": {"title": None}},
        {"title": "Новое", "expected": None},
        {"author_id": 1, "expected": {"author_id": True}},
        {"title": "Новое", "expected": {"title": "Первое название", "unknown": 42}},
    ]:
        assert (await client.patch(path, json=body, headers=headers)).status_code == 422
    assert (await client.get(path)).json()["title"] == "Первое название"


async def test_exact_expected_values_for_old_imports(
    application: FastAPI, client: AsyncClient, headers: dict[str, str]
) -> None:
    path = await make_book(client, headers)
    book = (await client.get(path)).json()
    category_path = f"/api/categories/{book['category_id']}"
    # Simulate the whitespace left by the former import truncation.
    async with application.state.session_factory() as session:
        await session.execute(
            update(Category)
            .where(Category.id == book["category_id"])
            .values(name="Проза ")
        )
        await session.execute(
            update(Book).where(Book.id == book["id"]).values(description="Текст ")
        )
        await session.commit()
    twin = await client.post("/api/categories", json={"name": "Проза"}, headers=headers)
    twin.raise_for_status()
    taken = {"name": "Проза", "expected": {"name": "Проза "}}
    assert (
        await client.patch(category_path, json=taken, headers=headers)
    ).status_code == 409
    change = {"name": " Проза XX века ", "expected": {"name": "Проза "}}
    response = await client.patch(category_path, json=change, headers=headers)
    assert response.json() == {"id": book["category_id"], "name": "Проза XX века"}
    assert (
        await client.get(f"/api/categories/{twin.json()['id']}")
    ).json() == twin.json()
    change = {"description": " Новый текст ", "expected": {"description": "Текст "}}
    saved = await client.patch(path, json=change, headers=headers)
    assert saved.json()["description"] == "Новый текст"
    assert saved.json()["category_id"] == book["category_id"]


@pytest.mark.parametrize(
    ("resource", "original", "changes"),
    [
        ("authors", {"full_name": "Автор", "birth_year": 1970}, {"birth_year": 1971}),
        ("categories", {"name": "Фантастика"}, {"name": "Научная фантастика"}),
    ],
)
async def test_delete_uses_snapshot_even_without_query_flag(
    client: AsyncClient,
    headers: dict[str, str],
    resource: str,
    original: dict,
    changes: dict,
) -> None:
    created = await client.post(f"/api/{resource}", json=original, headers=headers)
    path = f"/api/{resource}/{created.json()['id']}"
    assert (await client.patch(path, json=changes, headers=headers)).status_code == 200
    stale = await client.request("DELETE", path, json=original, headers=headers)
    assert stale.status_code == 412
    latest = {**original, **changes}
    stored = (await client.get(path)).json()
    assert {key: stored[key] for key in latest} == latest
    removed = await client.request("DELETE", path, json=latest, headers=headers)
    assert removed.status_code == 204
    assert (await client.get(path)).status_code == 404


async def test_stale_book_delete_preserves_reader_data(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    path = await make_book(client, headers)
    book = (await client.get(path)).json()
    snapshot = {
        key: book[key]
        for key in (
            "title",
            "description",
            "author_id",
            "category_id",
            "publication_year",
        )
    }
    guarded = path + "?if_unchanged=true"
    for incomplete in [None, {}, {"title": snapshot["title"]}]:
        invalid = await client.request(
            "DELETE", guarded, json=incomplete, headers=headers
        )
        assert invalid.status_code == 422
    favorite = await client.post(
        "/api/favorites", json={"book_id": book["id"]}, headers=headers
    )
    favorite.raise_for_status()
    review = await client.put(
        path + "/review", json={"rating": 5, "text": "Отзыв"}, headers=headers
    )
    review.raise_for_status()
    new_text = "Я" * 10000
    assert (
        await client.patch(path, json={"description": new_text}, headers=headers)
    ).status_code == 200
    assert (
        await client.request("DELETE", guarded, json=snapshot, headers=headers)
    ).status_code == 412
    latest = (await client.get(path)).json()
    assert latest["description"] == new_text and latest["reviews"] == [review.json()]
    assert [
        f["id"] for f in (await client.get("/api/favorites", headers=headers)).json()
    ] == [favorite.json()["id"]]
    removed = await client.request(
        "DELETE", guarded, json={**snapshot, "description": new_text}, headers=headers
    )
    assert removed.status_code == 204
    assert (await client.get(path)).status_code == 404


async def test_conditional_delete_and_patch_cannot_both_succeed(
    client: AsyncClient, headers: dict[str, str]
) -> None:
    original = {"name": "Первая категория"}
    created = await client.post("/api/categories", headers=headers, json=original)
    path = f"/api/categories/{created.json()['id']}"
    changed, removed = await asyncio.gather(
        client.patch(
            path, headers=headers, json={"name": "Правка", "expected": original}
        ),
        client.request(
            "DELETE", path + "?if_unchanged=true", headers=headers, json=original
        ),
    )
    assert (changed.status_code, removed.status_code) in {(200, 412), (404, 204)}
