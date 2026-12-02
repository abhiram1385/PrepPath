"""Find files that repeat each other: identical copies and near-identical text."""

import re
from collections import defaultdict

from preppath import config
from preppath.ingest.models import Document


def exact_duplicates(documents: list[Document]) -> dict[str, str]:
    """Map each redundant Drive ID to the Drive ID of the copy that is kept."""
    copies_by_hash = defaultdict(list)
    for document in documents:
        if document.sha256:  # without a hash there is nothing to compare
            copies_by_hash[document.sha256].append(document)

    redundant = {}
    for copies in copies_by_hash.values():
        # Keep the shortest path, which tends to avoid "Copy of x" and "x (1)".
        # Path and ID break ties, so the input order never changes the choice.
        kept, *others = sorted(
            copies, key=lambda d: (len(d.path), d.path, d.drive_id)
        )
        for other in others:
            redundant[other.drive_id] = kept.drive_id
    return redundant


def near_duplicates(texts: dict[str, str]) -> dict[str, list[tuple[str, float]]]:
    """Map each Drive ID to the other files with very similar text.

    Similarity is the Jaccard similarity of two sets of shingles: the number of
    shingles both texts have, divided by the number either text has. Only IDs
    with at least one match appear, each list with the most similar first.
    """
    shingles = {}
    for drive_id, text in texts.items():
        found = _shingles(text)
        if len(found) >= config.NEAR_DUPLICATE_MIN_SHINGLES:
            shingles[drive_id] = found

    threshold = config.NEAR_DUPLICATE_SIMILARITY
    smallest_first = sorted(shingles, key=lambda i: (len(shingles[i]), i))
    matches = defaultdict(list)
    for position, first in enumerate(smallest_first):
        small = shingles[first]
        for second in smallest_first[position + 1 :]:
            large = shingles[second]
            # The similarity can never exceed smaller size / larger size. Every
            # later set is larger still, so none of them can match either. This
            # avoids most comparisons, such as a short handout against a book.
            if len(small) / len(large) < threshold:
                break
            shared = len(small & large)
            score = shared / (len(small) + len(large) - shared)
            if score >= threshold:
                matches[first].append((second, score))
                matches[second].append((first, score))

    return {
        drive_id: sorted(found, key=lambda match: (-match[1], match[0]))
        for drive_id, found in sorted(matches.items())
    }


def _shingles(text: str) -> set[int]:
    """Every run of SHINGLE_WORDS neighbouring words, ignoring case and symbols."""
    words = re.findall(r"\w+", text.casefold())
    runs = zip(*(words[start:] for start in range(config.SHINGLE_WORDS)))
    # A hash takes far less memory than the words, which matters for textbooks.
    # Two different runs sharing a 64-bit hash is too unlikely to matter.
    return {hash(run) for run in runs}
