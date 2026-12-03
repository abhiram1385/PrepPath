"""Tag each chunk with the topics it is about (our own code, no LLM).

For every topic, the cross-encoder scores every chunk against "name: description".
A chunk from one of the topic's lecture files gets a bonus. The chunk is tagged
with its best topic, and with a second one only if it scores almost as well. A
chunk that matches no topic well (timetables, marking schemes) gets no topic.

The tags are saved to data/topics/<course>_tags.json, the record that coverage
and PYQ weights use, and copied into the search index payloads as `topic_ids`.
"""

import csv
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

from preppath import config
from preppath.files import replace_file
from preppath.index.models import Chunk
from preppath.topics.draft import clean_name
from preppath.topics.graph import TopicGraph


@dataclass
class ChunkTags:
    chunk_id: str
    topic_ids: list[str]  # best first; may be empty
    scores: dict[str, float]  # topic ID -> score after the bonus, for every topic


def topic_query(name: str, description: str) -> str:
    return f"{name}: {description}" if description else name


def score_chunks(chunks: list[Chunk], topic_graph: TopicGraph, reranker) -> list[ChunkTags]:
    texts = [chunk.embedding_text() for chunk in chunks]
    files = [clean_name(chunk.name) for chunk in chunks]
    scores = [dict() for _ in chunks]
    for topic in topic_graph.topics:
        raw = reranker.scores(topic_query(topic.name, topic.description), texts)
        lectures = set(topic.lectures)
        for i, score in enumerate(raw):
            bonus = config.TOPIC_LECTURE_BONUS if files[i] in lectures else 0.0
            scores[i][topic.topic_id] = round(score + bonus, 3)
    return [ChunkTags(chunk.chunk_id, choose(s), s) for chunk, s in zip(chunks, scores)]


def choose(scores: dict[str, float]) -> list[str]:
    """The topics to tag, best first, from one chunk's scores."""
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if not ranked or ranked[0][1] < config.TOPIC_TAG_MIN_SCORE:
        return []
    best = ranked[0][1]
    return [tid for tid, score in ranked[: config.TOPIC_TAG_MAX]
            if score >= config.TOPIC_TAG_MIN_SCORE and score >= best - config.TOPIC_TAG_MARGIN]


def save_tags(tags: list[ChunkTags], path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps([asdict(t) for t in tags], indent=1), encoding="utf-8")
    replace_file(temporary, path)


def load_tags(path: Path) -> list[ChunkTags]:
    return [ChunkTags(**item) for item in json.loads(Path(path).read_text(encoding="utf-8"))]


def summary(tags: list[ChunkTags], chunks: list[Chunk], topic_graph: TopicGraph) -> list[str]:
    """Lines for the console: chunks per topic and untagged chunks by file type."""
    counts = {t.topic_id: 0 for t in topic_graph.topics}
    untagged = {}
    by_id = {c.chunk_id: c for c in chunks}
    for tag in tags:
        for tid in tag.topic_ids:
            counts[tid] += 1
        if not tag.topic_ids:
            kind = by_id[tag.chunk_id].doc_type
            untagged[kind] = untagged.get(kind, 0) + 1
    names = {t.topic_id: t.name for t in topic_graph.topics}
    lines = [f"{counts[tid]:4}  {names[tid]}" for tid in counts]
    lines.append("untagged: " + (", ".join(f"{n} {k}" for k, n in sorted(untagged.items())) or "none"))
    return lines


def retag(tags: list[ChunkTags]) -> list[ChunkTags]:
    """Choose topics again from saved scores, after a setting changed (no rescoring)."""
    return [ChunkTags(t.chunk_id, choose(t.scores), t.scores) for t in tags]


def write_spot_check(tags: list[ChunkTags], chunks: list[Chunk], topic_graph: TopicGraph,
                     path: Path, size: int = config.TOPIC_SPOT_CHECK_SIZE, seed: int = 361) -> int:
    """A sample of chunks for the owner to judge. Kept once the owner has judged any."""
    path = Path(path)
    if spot_check_result(path) is not None:
        return 0
    names = {t.topic_id: t.name for t in topic_graph.topics}
    by_id = {c.chunk_id: c for c in chunks}
    sample = random.Random(seed).sample(tags, min(size, len(tags)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["chunk_id", "file", "page", "heading", "text", "tagged_topics",
                         "correct", "better_topics"])
        for tag in sample:
            chunk = by_id[tag.chunk_id]
            writer.writerow([chunk.chunk_id, clean_name(chunk.name), chunk.page, chunk.heading,
                             " ".join(chunk.text.split())[:400],
                             "; ".join(names[t] for t in tag.topic_ids) or "(none)", "", ""])
    return len(sample)


def spot_check_result(path: Path) -> tuple[int, int, int] | None:
    """(correct, partly, judged) from the owner's sheet, or None if nothing is judged.

    'yes' = the tags are right; 'partly' = one right, one wrong or missing; 'no' = wrong.
    """
    path = Path(path)
    if not path.exists():
        return None
    with open(path, encoding="utf-8-sig", newline="") as file:
        answers = [row.get("correct", "").strip().lower() for row in csv.DictReader(file)]
    judged = [a for a in answers if a in ("yes", "partly", "no")]
    if not judged:
        return None
    return judged.count("yes"), judged.count("partly"), len(judged)
