"""Write a course's reviewed topics and questions to Supabase (laptop only).

The rows go to the tables in supabase/migrations/0002_phase5.sql, which signed-in
students can read but not change. Writing needs the Supabase secret key, which
bypasses row-level security: it lives in the laptop's .env only, is read by
scripts/topics.py, and is never used by the app (a test checks this).

Only reviewed data is written: topics the owner reviewed, questions marked
reviewed, and PYQ weights counted from those questions alone. Rows of the course
that are no longer in the files are removed, so Supabase mirrors the laptop.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from postgrest.types import ReturnMethod

from preppath.files import replace_file
from preppath.topics import graph as graph_module
from preppath.topics.coverage import TopicCoverage
from preppath.topics.graph import TopicGraph
from preppath.topics.papers import Question
from preppath.topics.weights import WeightReport

BATCH = 200  # rows per request


@dataclass
class PublishResult:
    topics_written: int
    topics_removed: int
    questions_written: int
    questions_removed: int


def topic_rows(topic_graph: TopicGraph, report: WeightReport,
               coverage: list[TopicCoverage]) -> list[dict]:
    order = {tid: n for n, tid in enumerate(graph_module.study_order(topic_graph), start=1)}
    weight = {w.topic_id: w for w in report.weights}
    covered = {c.topic_id: c for c in coverage}
    rows = []
    for topic in topic_graph.topics:
        w, c = weight[topic.topic_id], covered[topic.topic_id]
        rows.append({
            "course_code": topic_graph.course_code,
            "topic_id": topic.topic_id,
            "name": topic.name,
            "unit": topic.unit,
            "description": topic.description,
            "prerequisite_ids": list(topic.prerequisites),
            "study_order": order[topic.topic_id],
            "pyq_weight": round(w.weight, 4),
            "pyq_raw_share": round(w.raw_share, 4),
            "pyq_marks": w.marks,
            "pyq_questions": w.questions,
            "pyq_papers": w.papers,
            "pyq_papers_total": report.papers,
            "coverage": c.status,
            "coverage_detail": c.reason(),
        })
    return rows


def question_rows(course_code: str, questions: list[Question]) -> list[dict]:
    """Rows for the reviewed questions only."""
    return [{
        "course_code": course_code,
        "question_id": q.question_id,
        "source": "pyq",
        "exam_type": q.exam_type,
        "year": q.year,
        "number": q.number,
        "marks": q.marks,
        "type": q.type,
        "topic_ids": list(q.topic_ids),
        "text": q.text,
        "solution": q.solution,
        "file_name": q.file_name,
        "page": q.page,
        "drive_id": q.drive_id,
        "reviewed": True,
    } for q in questions if q.reviewed]


def publish(client, course_code: str, topics: list[dict], questions: list[dict]) -> PublishResult:
    """Make Supabase hold exactly these rows for the course. client: a secret-key client."""
    topics_removed = _mirror(client, "topics", "topic_id", course_code, topics)
    # Only past-paper rows: generated practice questions are published by scripts.practice.
    questions_removed = _mirror(client, "questions", "question_id", course_code, questions,
                                where={"source": "pyq"})
    return PublishResult(len(topics), topics_removed, len(questions), questions_removed)


class PublishedCopy:
    """The rows last written to Supabase, kept on the laptop.

    The app reads it in laptop mode (no login), so the owner sees the topic page
    exactly as students do without the app ever holding the secret key. Same
    methods as the store's topic reading.
    """

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def path(self, course_code: str) -> Path:
        return self.folder / f"{course_code}_published.json"

    def save(self, course_code: str, topics: list[dict], questions: list[dict]) -> None:
        path = self.path(course_code)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"topics": topics, "questions": questions}, indent=1),
                             encoding="utf-8")
        replace_file(temporary, path)

    def topics(self) -> list[dict]:
        rows = []
        for path in sorted(self.folder.glob("*_published.json")):
            rows += json.loads(path.read_text(encoding="utf-8"))["topics"]
        return sorted(rows, key=lambda r: (r["course_code"], r["study_order"]))

    def questions(self, course_code: str) -> list[dict]:
        path = self.path(course_code)
        if not path.exists():
            return []
        rows = json.loads(path.read_text(encoding="utf-8"))["questions"]
        return sorted(rows, key=lambda r: r["question_id"])


def _mirror(client, table: str, key: str, course_code: str, rows: list[dict],
            where: dict | None = None) -> int:
    """Upsert `rows`, then delete the course's rows (limited to `where`, column ->
    value) that are not among them. Returns how many were deleted."""
    for start in range(0, len(rows), BATCH):
        client.table(table).upsert(rows[start : start + BATCH], on_conflict=f"course_code,{key}",
                                   returning=ReturnMethod.minimal).execute()
    query = client.table(table).select(key).eq("course_code", course_code)
    for column, value in (where or {}).items():
        query = query.eq(column, value)
    present = query.execute().data or []
    keep = {row[key] for row in rows}
    stale = [row[key] for row in present if row[key] not in keep]
    for start in range(0, len(stale), BATCH):
        client.table(table).delete(returning=ReturnMethod.minimal) \
            .eq("course_code", course_code).in_(key, stale[start : start + BATCH]).execute()
    return len(stale)
