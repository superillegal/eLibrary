import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.models import Author, Book, Category

ENDPOINT = "/api/recommendations"
Headers = dict[str, str]

ASTRONOMY = (
    "Радиотелескоп обнаруживает пульсары, нейтронные звёзды и космические радиоволны."
)


async def test_history_upload_route_is_removed(client: AsyncClient) -> None:
    removed = f"{ENDPOINT}/goodreads"
    assert (await client.post(removed)).status_code == 404
    assert removed not in (await client.get("/openapi.json")).json()["paths"]


async def seed_catalog(
    application: FastAPI, rows: list[tuple[str, str, str, str]]
) -> list[int]:
    """Create real catalog rows in the test database, independent of production IDs."""
    async with application.state.session_factory() as session:
        authors = {a: Author(full_name=a, birth_year=1970) for _, a, _, _ in rows}
        categories = {c: Category(name=c) for _, _, c, _ in rows}
        session.add_all([*authors.values(), *categories.values()])
        await session.flush()
        books = [
            Book(
                title=t,
                author_id=authors[a].id,
                category_id=categories[c].id,
                description=d,
                publication_year=2017,
            )
            for t, a, c, d in rows
        ]
        session.add_all(books)
        await session.commit()
        return [book.id for book in books]


async def complete(client: AsyncClient, headers: Headers, book: int) -> None:
    response = await client.post(
        "/api/favorites", headers=headers, json={"book_id": book}
    )
    response.raise_for_status()
    favorite_id = response.json()["id"]
    response = await client.patch(
        f"/api/favorites/{favorite_id}",
        headers=headers,
        json={"reading_status": "completed"},
    )
    response.raise_for_status()


async def rate(client: AsyncClient, headers: Headers, book: int, stars: int) -> None:
    response = await client.put(
        f"/api/books/{book}/review",
        headers=headers,
        json={"rating": stars, "text": "Отзыв"},
    )
    response.raise_for_status()


async def test_new_titles_rank_by_content_and_live_edits(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    finished, distant, close, cross_genre, unrelated = await seed_catalog(
        application,
        [
            ("Антенна", "Первый автор", "Наука", ASTRONOMY),
            (
                "Берег",
                "Другой автор",
                "Наука",
                "Высокие приливы размывают пляжи и прибрежные утёсы.",
            ),
            ("Обсерватория", "Другой автор", "Наука", ASTRONOMY),
            ("Сигналы", "Третий автор", "Документалистика", ASTRONOMY),
            (
                "Витражи",
                "Третий автор",
                "Документалистика",
                "Мастерская стеклодува в Венеции.",
            ),
        ],
    )
    await complete(client, headers, finished)
    result = await client.get(ENDPOINT, headers=headers)
    result.raise_for_status()
    rows = result.json()
    ids = [row["id"] for row in rows]
    assert set(ids) == {close, distant, cross_genre}
    assert ids.index(close) < ids.index(distant)
    assert rows == sorted(rows, key=lambda row: (-row["relevance"], row["id"]))
    assert all(row["reasons"] and all(row["reasons"]) for row in rows)
    # A new work can earn a recommendation through its description alone.
    assert next(row for row in rows if row["id"] == cross_genre)["score"] == 0
    page = await client.get(ENDPOINT, headers=headers, params={"offset": 1, "limit": 1})
    assert page.json() == rows[1:2]
    response = await client.patch(
        f"/api/books/{unrelated}", headers=headers, json={"description": ASTRONOMY}
    )
    response.raise_for_status()
    fresh = (await client.get(ENDPOINT, headers=headers)).json()
    assert unrelated in {row["id"] for row in fresh}


async def test_reviews_supply_and_override_implicit_preferences(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    liked, similar, other = await seed_catalog(
        application,
        [
            ("Наблюдения", "Исследователь", "Наука", ASTRONOMY),
            ("Телескопы", "Физик", "Практикум", ASTRONOMY),
            (
                "Атлас моря",
                "Картограф",
                "География",
                "Береговые течения и мангровые заросли.",
            ),
        ],
    )
    await rate(client, headers, liked, 5)
    results = (await client.get(ENDPOINT, headers=headers)).json()
    assert [row["id"] for row in results] == [similar]
    credentials = {"username": "different-reader", "password": "other-password"}
    registration = await client.post(
        "/api/auth/register",
        json={**credentials, "first_name": "Иван", "last_name": "Иванов"},
    )
    registration.raise_for_status()
    auth = await client.post("/api/auth/login", json=credentials)
    other_reader = {"Authorization": f"Bearer {auth.json()['access_token']}"}
    assert (await client.get(ENDPOINT, headers=other_reader)).json() == []
    await complete(client, headers, liked)
    for stars in (1, 2, 3):
        await rate(client, headers, liked, stars)
        assert (await client.get(ENDPOINT, headers=headers)).json() == []
    await rate(client, headers, liked, 4)
    await rate(client, headers, other, 2)
    assert [
        row["id"] for row in (await client.get(ENDPOINT, headers=headers)).json()
    ] == [similar]
    await rate(client, headers, similar, 3)
    assert (await client.get(ENDPOINT, headers=headers)).json() == []


async def test_known_history_can_recommend_without_metadata_overlap(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    read, jane_austen, wells = await seed_catalog(
        application,
        [
            ("1984", "Джордж Оруэлл", "Антиутопия", "Слежка и цензура."),
            (
                "Гордость и предубеждение",
                "Джейн Остин",
                "Классика",
                "Знакомство двух семей.",
            ),
            (
                "Машина времени",
                "Герберт Уэллс",
                "Фантастика",
                "Путешествие изобретателя.",
            ),
        ],
    )
    await rate(client, headers, read, 5)
    rows = (await client.get(ENDPOINT, headers=headers)).json()
    assert rows
    assert {row["id"] for row in rows} <= {jane_austen, wells}
    assert all(row["score"] == 0 and row["reasons"] for row in rows)


async def test_bad_review_lowers_candidates_with_similar_content(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    liked, forests, maps, disliked = await seed_catalog(
        application,
        [
            (
                "Хроника",
                "Автор хроники",
                "Очерки",
                "Городские ярмарки и ремесленные гильдии.",
            ),
            (
                "Следопыт",
                "Путешественник",
                "Очерки",
                "Кедровые леса, бурые медведи и таёжные тропы.",
            ),
            ("Атлас", "Картограф", "Очерки", "Речные дельты и морские проливы."),
            (
                "Заповедник",
                "Биолог",
                "Зоология",
                "Кедровые леса, бурые медведи и таёжные тропы.",
            ),
        ],
    )
    await rate(client, headers, liked, 5)
    before = (await client.get(ENDPOINT, headers=headers)).json()
    assert [row["id"] for row in before] == [forests, maps]
    await rate(client, headers, disliked, 1)
    after = (await client.get(ENDPOINT, headers=headers)).json()
    assert after[0]["id"] == maps
    assert {row["id"] for row in after}.isdisjoint({liked, disliked})


async def test_completed_work_uses_audience_signal_and_deduplicates_editions(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    read, read_translation, candidate, candidate_translation = await seed_catalog(
        application,
        [
            ("Машина времени", "Герберт Уэллс", "Фантастика", "Хронология."),
            ("The Time Machine", "H. G. Wells", "Зарубежная проза", "Изобретатель."),
            ("Путешествие к центру Земли", "Жюль Верн", "Приключения", "Вулканология."),
            (
                "Journey to the Center of the Earth",
                "Jules Verne",
                "Экспедиции",
                "Минералогия.",
            ),
        ],
    )
    await complete(client, headers, read)
    results = (await client.get(ENDPOINT, headers=headers)).json()
    assert len(results) == 1
    assert results[0]["id"] in {candidate, candidate_translation}
    assert results[0]["score"] == 0
    assert results[0]["reasons"]
    assert results[0]["id"] != read_translation


async def test_placeholder_is_not_a_shared_interest(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    placeholder = "Описание отсутствует в Open Library."
    finished, similar, unrelated = await seed_catalog(
        application,
        [
            ("Астрономия", "Наблюдатель", "Наука", placeholder),
            ("Кометы", "Физик", "Наука", placeholder),
            ("Кулинария", "Повар", "Кухня", placeholder),
        ],
    )
    await complete(client, headers, finished)
    rows = (await client.get(ENDPOINT, headers=headers)).json()
    assert [row["id"] for row in rows] == [similar]
    assert rows[0]["author_name"] == "Физик"
    assert rows[0]["reasons"] == ["Та же категория, что у «Астрономия»"]


async def test_shared_missing_category_is_not_a_reader_preference(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    finished, similar, unrelated = await seed_catalog(
        application,
        [
            ("Астрономия", "Наблюдатель", "Без категории", ASTRONOMY),
            ("Кометы", "Физик", "Без категории", ASTRONOMY),
            ("Кулинария", "Повар", "Без категории", "Рецепты хлеба."),
        ],
    )
    await complete(client, headers, finished)
    rows = (await client.get(ENDPOINT, headers=headers)).json()
    assert [row["id"] for row in rows] == [similar]
    assert rows[0]["score"] == 0
    assert rows[0]["reasons"] == ["Похожие слова в названии или описании «Астрономия»"]


async def test_most_recent_change_of_rating_wins_across_editions(
    application: FastAPI, client: AsyncClient, headers: Headers
) -> None:
    original, translation, another = await seed_catalog(
        application,
        [
            ("Машина времени", "Герберт Уэллс", "Фантастика", "Хронология."),
            ("The Time Machine", "H. G. Wells", "Фантастика", "Изобретатель."),
            ("Кометы", "Герберт Уэллс", "Фантастика", "Астрономия."),
        ],
    )
    await rate(client, headers, original, 1)
    await rate(client, headers, translation, 2)
    await rate(client, headers, original, 5)
    rows = (await client.get(ENDPOINT, headers=headers)).json()
    assert [row["id"] for row in rows] == [another]

    # Re-saving a different edition without changing its stars is idempotent.
    await rate(client, headers, translation, 2)
    updated = await client.put(
        f"/api/books/{translation}/review",
        headers=headers,
        json={"rating": 2, "text": "Исправлен текст отзыва"},
    )
    updated.raise_for_status()
    assert (await client.get(ENDPOINT, headers=headers)).json() == rows
    await rate(client, headers, translation, 1)
    assert (await client.get(ENDPOINT, headers=headers)).json() == []


@pytest.mark.parametrize(
    ("title", "name"),
    [("Записки", "Иван Петров"), ("Машина времени", "Герберт Уэллс")],
)
async def test_namesakes_with_same_title_are_separate_works(
    application: FastAPI, client: AsyncClient, headers: Headers, title: str, name: str
) -> None:
    (finished,) = await seed_catalog(application, [(title, name, "Проза", "Письма.")])
    async with application.state.session_factory() as session:
        category_id = (await session.get(Book, finished)).category_id
        author = Author(full_name=name, birth_year=1921)
        session.add(author)
        await session.flush()
        namesake = Book(
            title=title,
            description="Размышления.",
            author_id=author.id,
            category_id=category_id,
            publication_year=1967,
        )
        session.add(namesake)
        await session.commit()
        other_id = namesake.id
    await complete(client, headers, finished)
    rows = (await client.get(ENDPOINT, headers=headers)).json()
    assert [row["id"] for row in rows] == [other_id]
    assert all("Тот же автор" not in reason for reason in rows[0]["reasons"])


@pytest.mark.parametrize(
    ("title", "author"),
    [("Избранное", "Составитель"), ("Машина времени", "Герберт Уэллс")],
)
async def test_open_library_ids_distinguish_works_with_matching_metadata(
    application: FastAPI, client: AsyncClient, headers: Headers, title: str, author: str
) -> None:
    history, manual, related = await seed_catalog(
        application,
        [
            ("1984", "Джордж Оруэлл", "Проза", "Слежка и цензура."),
            (title, author, "Проза", "Морские рассказы."),
            ("Радиоастрономия", "Наблюдатель", "Наука", ASTRONOMY),
        ],
    )

    async def add_import(work_id: str, year: int, description: str) -> int:
        async with application.state.session_factory() as session:
            original = await session.get(Book, manual)
            book = Book(
                title=title,
                author_id=original.author_id,
                category_id=original.category_id,
                description=description,
                publication_year=year,
                open_library_id=work_id,
            )
            session.add(book)
            await session.commit()
            return book.id

    async def picks() -> dict[int, dict]:
        response = await client.get(ENDPOINT, headers=headers)
        response.raise_for_status()
        return {row["id"]: row for row in response.json()}

    first = await add_import("OL1001W", 1980, ASTRONOMY)
    await rate(client, headers, history, 5)
    assert len({manual, first}.intersection(await picks())) == 1
    await rate(client, headers, manual, 5)
    assert {manual, first}.isdisjoint(await picks())

    second = await add_import("OL1002W", 1999, "Морские рассказы.")
    rows = await picks()
    assert rows[first]["open_library_id"] == "OL1001W"
    assert rows[second]["open_library_id"] == "OL1002W"
    assert manual not in rows
    for book_id in (first, second):
        assert all("по модели" not in reason for reason in rows[book_id]["reasons"])

    # Keep only the two conflicting reviews. Each applies to its own work.
    await rate(client, headers, history, 3)
    await rate(client, headers, manual, 3)
    await complete(client, headers, first)
    assert second in await picks()
    await rate(client, headers, first, 5)
    await rate(client, headers, second, 1)
    assert set(await picks()) == {related}
