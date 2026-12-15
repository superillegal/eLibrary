"""Measure top-three hits on a fixed sample using the library's live ranker."""

import json
from pathlib import Path

from app.services.shelf_content import ShelfBook
from app.services.shelf_ranking import rank_shelf


def baseline(catalog: list[ShelfBook], completed: set[int]) -> list[int]:
    read = [book for book in catalog if book.id in completed]
    scores = {
        book.id: sum(
            (book.author_id == other.author_id)
            + (book.category_id == other.category_id)
            for other in read
        )
        for book in catalog
        if book.id not in completed
    }
    return sorted(
        (key for key, score in scores.items() if score),
        key=lambda key: (-scores[key], key),
    )


def main() -> None:
    fixture_path = Path(__file__).with_name("fixtures") / "shelf_benchmark.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    catalog = [ShelfBook(**book) for book in fixture["catalog"]]
    hits = {"Автор и категория": 0, "Прочитано": 0, "Прочитано и оценки": 0}
    for case in fixture["cases"]:
        ratings = [(book_id, stars) for book_id, stars in case["ratings"]]
        completed = {book_id for book_id, _ in ratings}
        target = case["target"]
        hits["Автор и категория"] += target in baseline(catalog, completed)[:3]
        for name, signals in (("Прочитано", []), ("Прочитано и оценки", ratings)):
            ranked = rank_shelf(catalog, completed, signals)
            hits[name] += any(pick.book_id == target for pick in ranked[:3])

    count = len(fixture["cases"])
    for name, matches in hits.items():
        print(f"{name}: {matches}/{count} ({matches / count:.1%} hit@3)")


if __name__ == "__main__":
    main()
