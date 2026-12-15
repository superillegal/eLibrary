"""CPU recommendations from local ratings and anonymous Goodbooks reading groups."""

from functools import cache
from pathlib import Path

import numpy as np
from numpy.typing import NDArray


class LocalModel:
    def __init__(self) -> None:
        weights = Path(__file__).with_name("local_weights.npz")
        with np.load(weights, allow_pickle=False) as data:
            self.coeff = data["coeff"]
            self.bias = data["bias"]
            self.pairs = data["pairs"]
            self.audience = data["audience"]
            self.votes = data["votes"]
            self.scale = data["scale"].item()
            self.vote_share = data["vote_share"].item()
        self.audience_sizes = self.audience.sum(axis=1)
        self.total_votes = self.votes.sum(axis=0, dtype=np.float64)
        self.supported = self.total_votes > 0

    def neighbor_votes(self, seen: NDArray) -> NDArray:
        # Each row represents anonymous readers with the same set of rated works.
        overlap = self.audience[:, seen].sum(axis=1)
        jaccard = overlap / (self.audience_sizes + seen.sum() - overlap)
        weights = np.exp(self.scale * (jaccard - jaccard.max()))
        return weights @ self.votes

    def rated(self, history: list[tuple[int, int]]) -> dict[int, float]:
        indices, stars = np.asarray(history, dtype=int).T
        indices = indices - 1
        liked = indices[stars >= 4]
        values = np.zeros(len(self.bias), dtype=np.float32)
        values[indices] = stars
        seen = values > 0
        available = self.supported & ~seen
        if not available.any():
            return {}

        latest = np.zeros_like(values)
        previous = np.zeros_like(values)
        latest[liked[-1]] = 1
        if len(liked) >= 2:
            previous[liked[-2]] = 1
        last_rated = np.zeros_like(values)
        last_rated[indices[-1]] = 1
        decay = np.zeros_like(values)
        n = len(history)
        decay[indices] = 0.6 ** np.arange(n - 1, -1, -1)
        pair_features = 0.5 * (seen[self.pairs[:, 0]] & seen[self.pairs[:, 1]])
        # Feature order is the one used to fit the coefficient matrix.
        features = np.concatenate(
            (
                seen,
                values >= 4,
                latest,
                previous,
                [len(liked) / 5, n / 8],
                np.where(seen, values - 3.75, 0),
                last_rated,
                decay,
                [values.sum() / n - 3.75, len(liked) / n, stars[-1] - 3.75],
                pair_features,
            )
        ).astype(np.float32)
        # Keep the original normalization over the snapshot for reproducibility.
        # Only works represented in the training data are offered to readers.
        logits = features @ self.coeff + self.bias
        linear = np.zeros_like(logits)
        linear[~seen] = np.exp(logits[~seen] - logits[~seen].max())
        linear /= linear.sum()
        votes = np.where(seen, 0, self.neighbor_votes(seen) + 1e-8)
        mixed = (1 - self.vote_share) * linear + self.vote_share * votes / votes.sum()
        return {int(i + 1): float(mixed[i]) for i in np.flatnonzero(available)}

    def completed(self, books: set[int]) -> dict[int, float]:
        seen = np.zeros(len(self.bias), dtype=bool)
        seen[[book - 1 for book in books]] = True
        available = self.supported & ~seen
        if not available.any():
            return {}
        counts = self.neighbor_votes(seen)[available]
        baseline = self.total_votes[available]
        baseline = baseline / baseline.sum()
        # Positive excess probability identifies works associated with this shelf.
        # The comparison uses the same unread candidates on both sides.
        lift = counts / counts.sum() - baseline
        return {
            int(i + 1): float(delta)
            for i, delta in zip(np.flatnonzero(available), lift, strict=True)
            if delta > 0
        }


@cache
def _model() -> LocalModel:
    return LocalModel()


def local_probabilities(history: list[tuple[int, int]]) -> dict[int, float]:
    """Score unseen mapped works given unique mapped ratings in review order."""
    if not any(stars >= 4 for _, stars in history):
        return {}
    return _model().rated(history)


def completion_lifts(completed: set[int]) -> dict[int, float]:
    """Estimate interests from mapped completions without assigning stars."""
    if not completed:
        return {}
    return _model().completed(completed)
