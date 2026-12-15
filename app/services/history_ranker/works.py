"""Look up works represented in the local shelf model, independently of DB IDs."""

import json
import re
import unicodedata
from functools import cache
from pathlib import Path


def _normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    return re.sub(r"[\W_]+", "", text)


@cache
def _aliases() -> dict[tuple[str, str], int]:
    data = Path(__file__).with_name("works.json")
    return {
        (_normalized(title), _normalized(author)): work["model_id"]
        for work in json.loads(data.read_text(encoding="utf-8"))
        for title in work["titles"]
        for author in work["authors"]
    }


def snapshot_id(title: str, author: str) -> int | None:
    return _aliases().get((_normalized(title), _normalized(author)))
