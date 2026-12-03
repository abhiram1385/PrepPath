"""Write a course's practice questions to Supabase (laptop only).

All of a course's question rows are written together, in the `questions` table
(supabase/migrations/0002 and 0004), which signed-in students can read but not
change:

- reviewed past-paper questions, with the hint and next step the owner approved
  (the paper's own solution stays the last rung of the hint ladder);
- generated questions the owner approved, labelled source "generated", with
  their options or numerical answer, hint ladder and cited pages.

Rows of the course no longer approved are removed. A copy is kept on the laptop
for laptop mode. Writing needs the laptop's secret key (scripts/practice.py).
"""

import json
from pathlib import Path

from preppath.files import replace_file
from preppath.practice.hints import TopicHints
from preppath.practice.questions import APPROVED, MCQ, TopicQuestions
from preppath.topics.publish import _mirror

PAGE_FIELDS = ("number", "file_name", "page", "drive_id", "year", "doc_type")


def sources(cites: list[int], passages: list[dict]) -> list[dict]:
    """The cited passages' file, page and Drive ID (never their text)."""
    by_number = {p["number"]: p for p in passages}
    return [{k: by_number[c][k] for k in PAGE_FIELDS if k in by_number[c]}
            for c in cites if c in by_number]


def generated_rows(course_code: str, topics: list[TopicQuestions], topic_ids: set[str]) -> list[dict]:
    rows = []
    for item in topics:
        if item.topic_id not in topic_ids:
            continue
        for q in item.questions:
            if q["status"] != APPROVED:
                continue
            cited = sources(q["cites"], item.passages)
            first = cited[0] if cited else {}
            rows.append({
                "course_code": course_code, "question_id": q["question_id"], "source": "generated",
                "exam_type": "none", "year": "", "number": q["question_id"].rsplit("-", 1)[-1].upper(),
                "marks": None, "type": "objective" if q["kind"] == MCQ else "numerical",
                "topic_ids": [item.topic_id], "text": q["text"], "solution": q["solution"],
                "file_name": first.get("file_name", ""), "page": first.get("page", 1),
                "drive_id": first.get("drive_id", ""), "reviewed": True,
                "quick": bool(q["quick"]), "options": q["options"] if q["kind"] == MCQ else [],
                "correct": q["correct"] if q["kind"] == MCQ else None,
                "answer": q["answer"] if q["kind"] != MCQ else None,
                "unit": q["unit"] or "", "hint": q["hint"], "next_step": q["next_step"], "sources": cited,
            })
    return rows


def with_hints(pyq_rows: list[dict], hints: list[TopicHints]) -> list[dict]:
    """Past-paper rows with their approved hint and next step (empty otherwise)."""
    approved = {}
    for item in hints:
        for h in item.hints:
            if h["status"] == APPROVED:
                approved[h["question_id"]] = (h, sources(h["cites"], item.passages))
    rows = []
    for row in pyq_rows:
        hint, cited = approved.get(row["question_id"], ({}, []))
        rows.append({**row, "quick": False, "options": [], "correct": None, "answer": None, "unit": "",
                     "hint": hint.get("hint", ""), "next_step": hint.get("next_step", ""),
                     "sources": cited})
    return rows


def publish(client, course_code: str, rows: list[dict]) -> tuple[int, int]:
    """Make Supabase hold exactly these question rows for the course. Returns (written, removed)."""
    return len(rows), _mirror(client, "questions", "question_id", course_code, rows)


class PublishedQuestions:
    """The question rows last written to Supabase, kept on the laptop for laptop mode."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def path(self, course_code: str) -> Path:
        return self.folder / f"{course_code}_published.json"

    def save(self, course_code: str, rows: list[dict]) -> None:
        path = self.path(course_code)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
        replace_file(temporary, path)

    def questions(self, course_code: str) -> list[dict] | None:
        """None when nothing was published from here yet."""
        path = self.path(course_code)
        if not path.exists():
            return None
        return sorted(json.loads(path.read_text(encoding="utf-8")), key=lambda r: r["question_id"])
