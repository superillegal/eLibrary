import asyncio

import pytest
from httpx import AsyncClient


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
