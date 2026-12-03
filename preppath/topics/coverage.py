"""Coverage: how well the course material teaches each topic (our own code, no LLM).

Counted from the chunk tags, and only for chunks the students' chat can cite
(the chunks in the cloud index; scanned and handwritten files are laptop only):

- covered: at least config.COVERAGE_COVERED_CHUNKS chunks of slides or lecture notes;
- partial: fewer, or only other material (tutorials, solutions, past papers, handout);
- missing: no chunk at all.

A topic that is missing or partial can still be in the syllabus and in exams: the
chat will refuse or answer thinly there, and the planner must say so.
"""

from dataclasses import dataclass

from preppath import config
from preppath.index.models import Chunk
from preppath.topics.graph import TopicGraph
from preppath.topics.tagging import ChunkTags

COVERED, PARTIAL, MISSING = "covered", "partial", "missing"


@dataclass
class TopicCoverage:
    topic_id: str
    status: str  # COVERED, PARTIAL or MISSING
    teaching_chunks: int  # slides and lecture notes the chat can cite
    teaching_files: int
    other_chunks: int  # tutorials, solutions, past papers, handout the chat can cite
    laptop_only_chunks: int  # tagged, but in files kept out of the cloud index

    def reason(self) -> str:
        parts = [f"{_count(self.teaching_chunks, 'slide or note chunk')} in "
                 f"{_count(self.teaching_files, 'file')}",
                 f"{_count(self.other_chunks, 'other chunk')}"]
        if self.laptop_only_chunks:
            parts.append(f"{self.laptop_only_chunks} more on the laptop only")
        return "; ".join(parts)


def topic_coverage(tags: list[ChunkTags], chunks: list[Chunk], topic_graph: TopicGraph,
                   citable: set[str]) -> list[TopicCoverage]:
    """Coverage of every topic, in the graph's order. citable: chunk IDs in the cloud index."""
    by_id = {c.chunk_id: c for c in chunks}
    counts = {t.topic_id: {"teaching": 0, "files": set(), "other": 0, "laptop": 0}
              for t in topic_graph.topics}
    for tag in tags:
        chunk = by_id.get(tag.chunk_id)
        if chunk is None:
            continue  # tags of a chunk that is no longer indexed
        for tid in tag.topic_ids:
            if tid not in counts:
                continue
            count = counts[tid]
            if chunk.chunk_id not in citable:
                count["laptop"] += 1
            elif chunk.doc_type in config.TOPIC_SOURCE_TYPES:
                count["teaching"] += 1
                count["files"].add(chunk.drive_id)
            else:
                count["other"] += 1
    result = []
    for tid, count in counts.items():
        if count["teaching"] >= config.COVERAGE_COVERED_CHUNKS:
            status = COVERED
        elif count["teaching"] or count["other"]:
            status = PARTIAL
        else:
            status = MISSING
        result.append(TopicCoverage(tid, status, count["teaching"], len(count["files"]),
                                    count["other"], count["laptop"]))
    return result


def _count(n: int, thing: str) -> str:
    return f"{n} {thing}" + ("" if n == 1 else "s")
