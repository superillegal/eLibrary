"""Content similarity for any work currently in the library."""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass

from app.schemas.open_library import MISSING_DESCRIPTION


@dataclass(frozen=True)
class ShelfBook:
    id: int
    title: str
    description: str
    author_id: int
    category_id: int | None
    author_name: str
    author_birth_year: int | None = None
    open_library_id: str | None = None


@dataclass(frozen=True)
class ContentScore:
    value: float
    reasons: list[str]


_WORDS = re.compile(r"[^\W\d_]+")
_RU_ENDING = re.compile(
    r"(?:иями|ями|ами|ого|его|ому|ему|ыми|ими|ах|ях|ов|ев|ам|ям|ом|ем|ой|ей|"
    r"ую|юю|ая|яя|ое|ее|ые|ие|ий|ый|их|ых|ию|ия|ии|а|я|ы|и|е|у|ю|о)$"
)
_STOPWORDS = frozenset(
    """
    a an and are as at be been book books by about describes description edition
    for from has have her his how in into is it its new novel of on or our story
    that the their them these they this those to was were what when which who
    will with without work
    без будет быть был была были было все всего всей весь где для если есть его
    еще как когда кто лишь между много может над них один она они оно под пока
    после при про своей свое свои свой среди также такой так то том тут уже что
    это этот эта эти этом этой через чем которых котором который которые
    автор автора авторы герои героя книга книги книге книгу книг описание
    описания описании повествует посвящена произведение рассказывает рассказ
    роман читатель читателю читателей
""".split()
)


def _terms(text: str) -> Iterator[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    for word in _WORDS.findall(normalized):
        if len(word) < 3 or word in _STOPWORDS:
            continue
        if "а" <= word[0] <= "я":
            stem = _RU_ENDING.sub("", word)
        elif word.endswith("ies"):
            stem = word[:-3] + "y"
        elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
            stem = word[:-1]
        else:
            stem = word
        yield stem if len(stem) >= 3 else word


def _vectors(catalog: list[ShelfBook]) -> dict[int, dict[str, float]]:
    documents = {}
    frequencies: Counter[str] = Counter()
    for book in catalog:
        # Legacy imports stored this display message in place of catalogue text.
        description = book.description.strip()
        if description == MISSING_DESCRIPTION:
            description = ""
        terms = Counter(_terms(description))
        titles = Counter(_terms(book.title))
        for token, count in titles.items():
            terms[token] += 2 * count
        documents[book.id] = terms
        frequencies.update(terms.keys())

    size = len(catalog)
    vectors = {}
    for book_id, terms in documents.items():
        # Ignore boilerplate repeated across the catalogue. In very small
        # catalogues a term shared by two relevant books may appear everywhere.
        vector = {
            token: (1 + math.log(count)) * (1 + math.log((size + 1) / (df + 1)))
            for token, count in terms.items()
            if (df := frequencies[token]) < size or size < 4
        }
        norm = math.sqrt(sum(weight * weight for weight in vector.values()))
        vectors[book_id] = {token: weight / norm for token, weight in vector.items()}
    return vectors


def _cosine(left: dict[str, float], right: dict[str, float]) -> float:
    shared = left.keys() & right.keys()
    similarity = sum(left[token] * right[token] for token in sorted(shared))
    # A single word can identify a theme in two short titles. In long blurbs
    # require more than an incidental mention before explaining a match.
    threshold = 0.25 if len(shared) == 1 else 0.10
    return similarity if similarity >= threshold else 0.0


def content_scores(
    catalog: list[ShelfBook], preferences: dict[int, float]
) -> dict[int, ContentScore]:
    """Rank against signed reader preferences on a scale from -1 to 1."""
    history = [(b, preferences[b.id]) for b in catalog if preferences.get(b.id)]
    if not any(weight > 0 for _, weight in history):
        return {}
    vectors = _vectors(catalog)
    total_weight = sum(abs(weight) for _, weight in history)
    scores = {}
    for candidate in catalog:
        if candidate.id in preferences:
            continue
        total = strongest = weakest = 0.0
        # Keep one representative reference per positive signal.
        explanations: dict[str, tuple[float, str]] = {}
        for book, weight in history:
            similarity = _cosine(vectors[candidate.id], vectors[book.id])
            signals = (
                ("Похожие слова в названии или описании", 0.60 * similarity),
                ("Тот же автор, что у", 0.27 * (candidate.author_id == book.author_id)),
                (
                    "Та же категория, что у",
                    0.13
                    * (
                        candidate.category_id is not None
                        and candidate.category_id == book.category_id
                    ),
                ),
            )
            match = weight * sum(value for _, value in signals)
            total += match
            strongest = max(strongest, match)
            weakest = min(weakest, match)
            for label, amount in signals:
                contribution = weight * amount
                if contribution > explanations.get(label, (0.0, ""))[0]:
                    explanations[label] = (contribution, book.title)

        # The mean rewards recurring interests; the strongest match preserves a
        # specific interest even when this reader has an otherwise varied shelf.
        value = 0.60 * total / total_weight + 0.40 * (strongest + weakest)
        if value > 0 and explanations:
            ordered = sorted(explanations, key=lambda key: -explanations[key][0])
            reasons = [f"{key} «{explanations[key][1]}»" for key in ordered]
            scores[candidate.id] = ContentScore(min(1.0, value), reasons)
    return scores
