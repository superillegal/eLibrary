"""Combine catalogue content with reading patterns learned from anonymous ratings."""

from collections import Counter
from dataclasses import dataclass

from app.services.history_ranker.local import completion_lifts, local_probabilities
from app.services.history_ranker.works import snapshot_id
from app.services.shelf_content import ShelfBook, content_scores


@dataclass(frozen=True)
class ShelfPick:
    book_id: int
    score: int  # Legacy count of completed books sharing the author or category.
    relevance: float
    reasons: list[str]


def rank_shelf(
    catalog: list[ShelfBook], completed: set[int], reviews: list[tuple[int, int]]
) -> list[ShelfPick]:
    """Reviews arrive in creation order. Completions have no recorded chronology."""
    by_id = {book.id: book for book in catalog}
    slots = {b.id: snapshot_id(b.title, b.author_name) for b in catalog}
    # Different editions can share an identity. Keep the latest explicit rating
    # of the work, and exclude other editions when returning candidates.
    works = {
        b.id: slots[b.id]
        or (b.title.strip().casefold(), b.author_name.strip().casefold())
        for b in catalog
    }
    inputs: dict[int | tuple[str, str], tuple[int, int | None]] = {}
    for book_id in sorted(completed):
        if book_id in by_id:
            inputs.setdefault(works[book_id], (book_id, None))
    for book_id, stars in reviews:
        if book_id in by_id:
            key = works[book_id]
            inputs.pop(key, None)
            inputs[key] = (book_id, stars)

    preferences = {}
    rated_history = []
    implicit_slots = set()
    positive_weight = known_weight = 0.0
    star_weights = {1: -1.0, 2: -0.5, 3: 0.0, 4: 0.75, 5: 1.0}
    for book_id, stars in inputs.values():
        strength = 0.5 if stars is None else star_weights[stars]
        preferences[book_id] = strength
        positive_weight += max(0.0, strength)
        slot = slots[book_id]
        if slot is not None:
            known_weight += max(0.0, strength)
            if stars is None:
                implicit_slots.add(slot)
            else:
                rated_history.append((slot, stars))
    if not positive_weight:
        return []

    content = content_scores(catalog, preferences)
    rated = local_probabilities(rated_history)
    liked_slots = {slot for slot, stars in rated_history if stars >= 4}
    implicit = completion_lifts(implicit_slots | liked_slots) if implicit_slots else {}
    rated_peak = max(rated.values(), default=0.0)
    implicit_peak = max(implicit.values(), default=0.0)
    # A model covering a small part of this reader's interests has less say.
    coverage = known_weight / positive_weight
    rated_share = 0.80 * coverage if rated_peak else 0.0
    implicit_share = (1.0 - rated_share) * 0.45 * coverage if implicit_peak else 0.0
    authors = Counter(by_id[b].author_id for b in completed if b in by_id)
    categories = Counter(by_id[b].category_id for b in completed if b in by_id)
    best_editions: dict[int | tuple[str, str], ShelfPick] = {}
    for book in sorted(catalog, key=lambda b: b.id):
        key = works[book.id]
        if key in inputs:
            continue
        slot = slots[book.id]
        match = content.get(book.id)
        relevance = match.value if match else 0.0
        reasons = list(match.reasons) if match else []
        if slot is not None:
            rated_strength = rated.get(slot, 0.0) / rated_peak if rated_peak else 0.0
            lift = implicit.get(slot, 0.0) / implicit_peak if implicit_peak else 0.0
            # Keep the catalogue-only signal at full strength on unfamiliar works.
            relevance *= 1.0 - rated_share - implicit_share
            if rated_strength >= 0.05:
                relevance += rated_share * rated_strength
                reasons.append("Рекомендация по модели читательских оценок.")
            if lift >= 0.10:
                relevance += implicit_share * lift
                reasons.append("Эту книгу чаще выбирали читатели с похожей полкой.")
        if relevance > 0:
            pick = ShelfPick(
                book.id,
                authors[book.author_id] + categories[book.category_id],
                round(relevance, 8),
                reasons,
            )
            if (
                key not in best_editions
                or pick.relevance > best_editions[key].relevance
            ):
                best_editions[key] = pick
    return sorted(
        best_editions.values(), key=lambda pick: (-pick.relevance, pick.book_id)
    )
