import asyncio

import pytest
from httpx import AsyncClient


@pytest.fixture
async def review_path(client: AsyncClient, headers: dict[str, str]) -> str:
    async def create(resource: str, data: dict) -> int:
        response = await client.post(f"/api/{resource}", json=data, headers=headers)
        response.raise_for_status()
        return response.json()["id"]

    book = await create(
        "books",
        {
            "title": "Издание",
            "description": "Для отзывов",
            "publication_year": 2010,
            "author_id": await create(
                "authors", {"full_name": "Автор", "birth_year": 1950}
            ),
            "category_id": await create("categories", {"name": "Книги"}),
        },
    )
    return f"/api/books/{book}/review"


async def test_first_publication_is_atomic(client, headers, review_path):
    results = await asyncio.gather(
        *(
            client.post(
                review_path, json={"rating": n, "text": str(n)}, headers=headers
            )
            for n in (2, 4)
        )
    )
    assert sorted(result.status_code for result in results) == [201, 409]
    saved = next(result.json() for result in results if result.status_code == 201)
    assert (await client.get(review_path + "s")).json() == [saved]


async def test_independent_edits_preserve_both_fields(client, headers, review_path):
    original = {"rating": 3, "text": "Первая версия"}
    (await client.put(review_path, json=original, headers=headers)).raise_for_status()
    changes = [{"rating": 5}, {"text": "Вторая версия"}]
    results = await asyncio.gather(
        *(
            client.patch(
                review_path, json={**change, "expected": original}, headers=headers
            )
            for change in changes
        )
    )
    assert [r.status_code for r in results] == [200, 200]
    (saved,) = (await client.get(review_path + "s")).json()
    assert saved["rating"] == 5 and saved["text"] == "Вторая версия"


async def test_conflicting_edits_are_atomic(client, headers, review_path):
    original = {"rating": 3, "text": "Начало"}
    (await client.post(review_path, json=original, headers=headers)).raise_for_status()
    changes = [{"rating": 5, "text": "Отлично"}, {"rating": 1, "text": "Плохо"}]
    results = await asyncio.gather(
        *(
            client.patch(
                review_path, json={**change, "expected": original}, headers=headers
            )
            for change in changes
        )
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    saved = next(r.json() for r in results if r.status_code == 200)
    assert (await client.get(review_path + "s")).json() == [saved]
    expected = {"rating": saved["rating"], "text": saved["text"]}
    retry = await client.patch(
        review_path,
        json={"text": "После сверки", "expected": expected},
        headers=headers,
    )
    assert retry.json() == {**saved, "text": "После сверки"}


async def test_review_patch_validation_and_missing_review(client, headers, review_path):
    original = {"rating": 3, "text": "Начало"}
    patch = {"text": "Правка", "expected": original}
    for data in [
        {"expected": original},
        {"text": "Без проверки"},
        {**patch, "text": None},
        {**patch, "rating": True},
        {**patch, "user_id": 1},
    ]:
        assert (
            await client.patch(review_path, json=data, headers=headers)
        ).status_code == 422
    assert (await client.patch(review_path, json=patch)).status_code == 401
    assert (
        await client.patch(review_path, json=patch, headers=headers)
    ).status_code == 404
    assert (
        await client.post("/api/books/999/review", json=original, headers=headers)
    ).status_code == 404
