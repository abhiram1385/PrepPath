"""Reciprocal rank fusion (RRF): one ranking made from several.

Each search (dense, sparse) returns its results best first. RRF ignores the
searches' own scores, which are not comparable, and uses only positions:

    score(item) = sum over the rankings that contain it of 1 / (k + rank)

with rank counted from 1. An item near the top of any ranking scores well, and
an item found by several searches scores better still. A larger k makes the
difference between the first and the tenth place smaller.

This is our own code, so it can be read and tested; Qdrant's server-side fusion
is not used.
"""

from fractions import Fraction

from preppath import config


def rrf(
    rankings: list[list[str]], k: int = config.RRF_K, limit: int | None = None
) -> list[tuple[str, float]]:
    """Fuse rankings of item IDs into one list of (item, score), best first.

    An item listed twice in the same ranking counts once, at its better place.
    Ties are broken deterministically: by the best place the item reached in
    any ranking, then by the item ID.
    """
    if k < 0:
        raise ValueError(f"k must not be negative, not {k}.")
    if limit is not None and limit < 0:
        raise ValueError(f"limit must not be negative, not {limit}.")

    # Fractions keep the sums exact, so equal scores really compare equal.
    scores: dict[str, Fraction] = {}
    best_rank: dict[str, int] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, item in enumerate(ranking, start=1):
            if item in seen:
                continue
            seen.add(item)
            scores[item] = scores.get(item, Fraction(0)) + Fraction(1, k + rank)
            best_rank[item] = min(best_rank.get(item, rank), rank)

    ordered = sorted(scores, key=lambda item: (-scores[item], best_rank[item], item))
    if limit is not None:
        ordered = ordered[:limit]
    return [(item, float(scores[item])) for item in ordered]
