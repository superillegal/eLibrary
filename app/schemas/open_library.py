from pydantic import BaseModel

WORK_ID_PATTERN = r"^OL[0-9]{1,16}W$"


class SearchItem(BaseModel):
    work_id: str
    title: str
    authors: list[str]
    first_publish_year: int | None
    cover_url: str | None


class SearchPage(BaseModel):
    page: int
    limit: int
    total: int
    items: list[SearchItem]


class WorkMetadata(BaseModel):
    work_id: str
    title: str
    author_name: str
    birth_year: int | None
    category: str
    publication_year: int
    description: str
    cover_url: str | None
