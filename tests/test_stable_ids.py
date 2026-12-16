import pytest
from httpx import AsyncClient


async def create_id(
    client: AsyncClient, headers: dict[str, str], resource: str, data: dict
) -> int:
    response = await client.post(f"/api/{resource}", json=data, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.parametrize(
    ("resource", "original", "field"),
    [
        ("authors", {"full_name": "Автор", "birth_year": 1910}, "full_name"),
        ("categories", {"name": "Классика"}, "name"),
    ],
)
async def test_retired_catalog_url_cannot_modify_recreated_entry(
    client: AsyncClient,
    headers: dict[str, str],
    resource: str,
    original: dict,
    field: str,
) -> None:
    first = await create_id(client, headers, resource, original)
    stale_path = f"/api/{resource}/{first}"
    assert (await client.delete(stale_path, headers=headers)).status_code == 204
    replacement = await create_id(client, headers, resource, original)
    assert replacement > first

    update = {field: "Старая правка", "expected": {field: original[field]}}
    assert (
        await client.patch(stale_path, json=update, headers=headers)
    ).status_code == 404
    assert (await client.delete(stale_path, headers=headers)).status_code == 404
    assert (await client.get(f"/api/{resource}/{replacement}")).json()[
        field
    ] == original[field]


@pytest.mark.parametrize("delete_book", [False, True])
async def test_retired_favorite_url_cannot_modify_another_book(
    client: AsyncClient, headers: dict[str, str], delete_book: bool
) -> None:
    author = await create_id(
        client, headers, "authors", {"full_name": "Автор", "birth_year": 1901}
    )
    category = await create_id(client, headers, "categories", {"name": "Проза"})
    edition = {
        "publication_year": 2000,
        "description": "Текст",
        "author_id": author,
        "category_id": category,
    }
    first_book = await create_id(
        client, headers, "books", {**edition, "title": "Первая"}
    )
    other_book = await create_id(
        client, headers, "books", {**edition, "title": "Вторая"}
    )
    first = await create_id(client, headers, "favorites", {"book_id": first_book})
    stale_path = f"/api/favorites/{first}"
    delete_path = f"/api/books/{first_book}" if delete_book else stale_path
    assert (await client.delete(delete_path, headers=headers)).status_code == 204
    replacement = await create_id(client, headers, "favorites", {"book_id": other_book})
    assert replacement > first

    status = {"reading_status": "completed"}
    assert (
        await client.patch(stale_path, json=status, headers=headers)
    ).status_code == 404
    assert (await client.delete(stale_path, headers=headers)).status_code == 404
    favorites = (await client.get("/api/favorites", headers=headers)).json()
    assert [
        (row["id"], row["book_id"], row["reading_status"]) for row in favorites
    ] == [(replacement, other_book, "not_started")]
