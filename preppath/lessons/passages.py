"""The course passages a topic's lesson may use (our own code, no LLM).

A topic's passages are its tagged chunks that the deployed chat can cite (the
chunks in Qdrant Cloud), so every citation in a lesson opens a page students can
reach. Teaching material (slides, lecture notes) comes first, newest year first,
so a lesson can prefer the current slides where sources differ; worked material
(tutorials, solutions, past papers) follows, for the solved example. Within each
group the chunks that match the topic best are kept, up to the limits in config.
"""

import re
from dataclasses import dataclass

from preppath import config
from preppath.index.models import Chunk
from preppath.topics.draft import clean_name
from preppath.topics.tagging import ChunkTags

WORKED_TYPES = ("tutorial", "solution", "pyq")


@dataclass
class Passage:
    number: int  # [n] in the lesson
    chunk_id: str
    drive_id: str
    file_name: str
    page: int
    year: str
    doc_type: str
    heading: str
    text: str

    def label(self) -> str:
        return (f"[{self.number}] {self.file_name}, page {self.page} "
                f"({self.doc_type.replace('_', ' ')}, {self.year or 'year unknown'})")


def topic_passages(topic_id: str, tags: list[ChunkTags], chunks: list[Chunk],
                   citable: set[str]) -> list[Passage]:
    by_id = {c.chunk_id: c for c in chunks}
    teaching, worked = [], []
    for tag in tags:
        chunk = by_id.get(tag.chunk_id)
        if chunk is None or topic_id not in tag.topic_ids or chunk.chunk_id not in citable:
            continue
        score = tag.scores.get(topic_id, 0.0)
        if chunk.doc_type in config.TOPIC_SOURCE_TYPES:
            teaching.append((score, chunk))
        elif chunk.doc_type in WORKED_TYPES:
            worked.append((score, chunk))
    chosen = (_best(teaching, config.LESSON_TEACHING_PASSAGES)
              + _best(worked, config.LESSON_WORKED_PASSAGES))
    passages, used = [], 0
    for chunk in chosen:
        if used + len(chunk.text) > config.LESSON_PASSAGE_CHARS and passages:
            break
        used += len(chunk.text)
        passages.append(Passage(len(passages) + 1, chunk.chunk_id, chunk.drive_id,
                                clean_name(chunk.name), chunk.page, chunk.year, chunk.doc_type,
                                chunk.heading, chunk.text))
    return passages


def _best(scored: list[tuple[float, Chunk]], limit: int) -> list[Chunk]:
    """The best-matching chunks, then put in reading order: newest year first,
    then file and page, so passages from one lecture stay together."""
    best = [c for _, c in sorted(scored, key=lambda sc: -sc[0])[:limit]]
    return sorted(best, key=lambda c: (-int(c.year) if c.year.isdigit() else 0,
                                       natural(c.name), c.page, c.position))


def natural(name: str) -> list:
    """Sort key that puts Lecture_9 before Lecture_11."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def enough(passages: list[Passage]) -> bool:
    return sum(len(p.text) for p in passages) >= config.LESSON_MIN_CHARS


def rebuild(records: list[dict], texts: dict[str, str]) -> list[Passage]:
    """A saved lesson's passages again, with their text from the index (chunk ID ->
    text), so the checks can run again without the LLM. A chunk no longer in the
    index gets empty text, so whatever cites it fails the checks."""
    return [Passage(**record, text=texts.get(record["chunk_id"], "")) for record in records]
