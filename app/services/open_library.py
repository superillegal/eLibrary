import asyncio
import math
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from fastapi import HTTPException

from app.schemas.open_library import (
    MISSING_DESCRIPTION,
    UNCATEGORIZED,
    WORK_ID_PATTERN,
    SearchItem,
    SearchPage,
    WorkMetadata,
)


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _list(value: object) -> list:
    return value if isinstance(value, list) else []


_BCE_OR_NEGATIVE = re.compile(
    r"(?<![a-z])b\.?\s*c(?:\.?\s*e)?\.?(?![a-z])|\bbefore (?:christ|(?:the )?common era)\b"
    r"|^[−-]\s*[0-9]|(?<!\w)[−-][0-9]",
    re.I,
)
_COMMON_ERA = re.compile(r"(?<![a-z])(?:a\.?\s*d|c\.?\s*e)\.?(?![a-z])", re.I)
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_DAY = r"[0-9]{1,2}(?:st|nd|rd|th)?"
_SHORT_YEAR_DATE = re.compile(
    rf"(?:(?:circa|ca\.?|c\.)\s*|(?:{_DAY}\s+{_MONTH}|{_MONTH}\s+{_DAY}),?\s+)?"
    r"([0-9]{1,2})\??",
    re.I,
)


def _year(value: object, *, birth_date: bool = False) -> int | None:
    date = _text(value)
    if type(value) is int:
        if 1 <= value <= 9999:
            return value
    elif not _BCE_OR_NEGATIVE.search(date):
        date = _COMMON_ERA.sub(" ", date).strip()
        # A one- or two-digit token might be a day. Only accept it as the
        # year in a recognizable date or when it stands on its own.
        match = re.search(r"\b([0-9]{3,})\b", date) or _SHORT_YEAR_DATE.fullmatch(date)
        if not match:
            return None
        digits = match[1].lstrip("0")
        if 1 <= len(digits) <= 4:
            return int(digits)

    if birth_date:
        # A known out-of-range birth date rules out every local namesake.
        raise HTTPException(
            422, "Год рождения автора должен быть в диапазоне от 1 до 9999 н. э."
        )
    return None


def _work_id(key: object) -> str | None:
    identifier = _text(key).removeprefix("/works/")
    return identifier if re.fullmatch(WORK_ID_PATTERN, identifier) else None


def _cover_url(cover_id: object) -> str | None:
    if type(cover_id) is int and cover_id > 0:
        return f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg"
    return None


def _retry_seconds(header: str | None) -> int:
    if header:
        try:
            if header.isascii() and header.isdigit() and len(header) <= 16:
                return max(1, int(header))
            until = parsedate_to_datetime(header)
            return max(1, math.ceil((until - datetime.now(UTC)).total_seconds()))
        except (TypeError, ValueError, OverflowError):
            pass
    return 1


def _limited(seconds: int) -> HTTPException:
    return HTTPException(
        429,
        "Open Library временно ограничила частоту запросов.",
        headers={"Retry-After": str(seconds)},
    )


class OpenLibrary:
    def __init__(self, client: httpx.AsyncClient, interval: float = 1.0) -> None:
        self.client = client
        self.interval = interval
        self._lock = asyncio.Lock()
        self._next_start = 0.0
        self._blocked_until = 0.0

    async def _get(
        self, path: str, params: dict[str, str | int] | None = None
    ) -> dict[str, Any]:
        clock = asyncio.get_running_loop().time
        # Only reserve a request start. A slow response must not block other readers.
        async with self._lock:
            wait = self._next_start - clock()
            if wait > 0 and self._blocked_until <= clock():
                await asyncio.sleep(wait)
            cooldown = self._blocked_until - clock()
            if cooldown > 0:
                raise _limited(math.ceil(cooldown))
            self._next_start = clock() + self.interval
        try:
            response = await self.client.get(
                path, params=params, follow_redirects=False
            )
        except httpx.TimeoutException as exc:
            raise HTTPException(504, "Open Library не ответила вовремя.") from exc
        except httpx.RequestError as exc:
            raise HTTPException(502, "Не удалось связаться с Open Library.") from exc
        if response.status_code == 429:
            until = clock() + _retry_seconds(response.headers.get("Retry-After"))
            self._blocked_until = max(self._blocked_until, until)
            raise _limited(max(1, math.ceil(self._blocked_until - clock())))
        if response.status_code == 404:
            raise HTTPException(404, "Запись не найдена в Open Library.")
        if not response.is_success:
            raise HTTPException(502, "Open Library вернула ошибку.")
        try:
            data = response.json()
        except ValueError as exc:
            raise HTTPException(502, "Open Library вернула некорректный JSON.") from exc
        if not isinstance(data, dict):
            raise HTTPException(502, "Неожиданный формат ответа Open Library.")
        return data

    async def search(
        self, *, title: str | None, author: str | None, page: int, limit: int
    ) -> SearchPage:
        params: dict[str, str | int] = {
            "fields": "key,title,author_name,first_publish_year,cover_i",
            "page": page,
            "limit": limit,
        }
        if title:
            params["title"] = title
        if author:
            params["author"] = author
        data = await self._get("/search.json", params)
        docs = data.get("docs")
        total = data.get("numFound", data.get("num_found"))
        if not isinstance(docs, list) or type(total) is not int or total < 0:
            raise HTTPException(502, "Неожиданный формат выдачи Open Library.")
        items = []
        for doc in docs[:limit]:
            if not isinstance(doc, dict):
                continue
            identifier = _work_id(doc.get("key"))
            book_title = _text(doc.get("title"))
            if identifier and book_title:
                items.append(
                    SearchItem(
                        work_id=identifier,
                        title=book_title,
                        authors=[
                            name.strip()
                            for name in _list(doc.get("author_name"))
                            if isinstance(name, str) and name.strip()
                        ],
                        first_publish_year=_year(doc.get("first_publish_year")),
                        cover_url=_cover_url(doc.get("cover_i")),
                    )
                )
        return SearchPage(page=page, limit=limit, total=total, items=items)

    async def fetch_work(self, work_id: str) -> WorkMetadata:
        if not re.fullmatch(WORK_ID_PATTERN, work_id):
            raise HTTPException(422, "Некорректный идентификатор произведения.")
        work = await self._get(f"/works/{work_id}.json")
        if "key" in work and _work_id(work["key"]) != work_id:
            raise HTTPException(502, "Open Library вернула другое произведение.")
        title = _text(work.get("title"))
        if not title or len(title) > 250:
            raise HTTPException(
                422, "Название произведения отсутствует или слишком длинное."
            )
        credits = _list(work.get("authors"))
        first = credits[0] if credits and isinstance(credits[0], dict) else {}
        author = first.get("author")
        author_key = _text(author.get("key")) if isinstance(author, dict) else ""
        if not re.fullmatch(r"/authors/OL[0-9]{1,16}A", author_key):
            raise HTTPException(422, "В записи отсутствует идентификатор автора.")
        details = await self._get(f"{author_key}.json")
        name = _text(details.get("name")) or _text(details.get("personal_name"))
        if not name or len(name) > 200:
            raise HTTPException(422, "Имя автора отсутствует или слишком длинное.")

        year = _year(work.get("first_publish_date")) or _year(
            work.get("first_publish_year")
        )
        # The index derives the first publication year from editions. Using the
        # same field as the public search keeps the selected and imported dates consistent.
        key = f"/works/{work_id}"
        try:
            index = await self._get(
                "/search.json",
                {"q": f"key:{key}", "fields": "key,first_publish_year", "limit": 1},
            )
            docs = index.get("docs")
            if not isinstance(docs, list):
                raise HTTPException(502, "Неожиданный формат выдачи Open Library.")
        except HTTPException as error:
            if year is None or error.status_code not in (502, 504):
                raise
            docs = []
        for doc in docs:
            if isinstance(doc, dict) and _work_id(doc.get("key")) == work_id:
                year = _year(doc.get("first_publish_year")) or year
                break
        if year is None:
            raise HTTPException(
                422, "В Open Library отсутствует год первой публикации."
            )

        description = work.get("description")
        if isinstance(description, dict):
            description = description.get("value")
        subject = next((_text(s) for s in _list(work.get("subjects")) if _text(s)), "")
        cover_url = next(
            (url for c in _list(work.get("covers")) if (url := _cover_url(c))), None
        )
        return WorkMetadata(
            work_id=work_id,
            title=title,
            author_name=name,
            birth_year=_year(details.get("birth_date"), birth_date=True),
            category=subject[:100].rstrip() or UNCATEGORIZED,
            publication_year=year,
            description=_text(description)[:10000].rstrip() or MISSING_DESCRIPTION,
            cover_url=cover_url,
        )
