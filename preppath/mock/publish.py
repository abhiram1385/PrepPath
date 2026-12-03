"""Write a course's approved mock papers to Supabase (laptop only).

A mock paper is published only when every slot of its blueprint has a question
and the owner approved all of them, so students never see a paper with holes or
unreviewed questions. Each paper is one row of `mock_papers`
(supabase/migrations/0006_phase8.sql): its sections, time, marks, the papers it
rests on, the few-papers warning and the questions with their answers, hints,
solutions and cited pages (never the passages' text). Students can read the
rows but not change them. Rows of papers no longer approved are removed. A copy
is kept on the laptop for laptop mode.
"""

import json
from pathlib import Path

from preppath.files import replace_file
from preppath.mock.questions import APPROVED, MockPaper
from preppath.practice.publish import sources
from preppath.topics.publish import _mirror

STUDENT_FIELDS = ("question_id", "section", "kind", "marks", "negative", "multiple", "topic_id", "text",
                  "options", "correct", "model_answer", "marking_points", "hint", "solution")


def ready(paper: MockPaper) -> list[str]:
    """Why the paper cannot be published yet (empty: it can)."""
    problems = []
    slots = [s["slot_id"] for s in paper.blueprint["slots"]]
    have = {q["slot_id"] for q in paper.questions}
    if missing := [s for s in slots if s not in have]:
        problems.append(f"{len(missing)} slots have no question")
    if waiting := [q["question_id"] for q in paper.questions if q["status"] != APPROVED]:
        problems.append(f"{len(waiting)} questions are not approved")
    return problems


def paper_row(paper: MockPaper) -> dict:
    blueprint = paper.blueprint
    questions = []
    for q in paper.questions:
        row = {k: q.get(k) for k in STUDENT_FIELDS}
        row["parts"] = [{k: p.get(k) for k in ("text", "answer", "unit", "marks")} for p in q.get("parts") or []]
        row["sources"] = sources(q.get("cites") or [], paper.passages.get(q["topic_id"], []))
        questions.append(row)
    return {
        "course_code": paper.course_code, "paper_id": paper.paper_id, "exam_type": paper.exam_type,
        "title": paper.title, "marks": sum(s["marks"] for s in blueprint["sections"]),
        "minutes": sum(s["minutes"] for s in blueprint["sections"]),
        "sections": [{k: s[k] for k in ("name", "marks", "minutes", "negative", "multiple", "template")}
                     for s in blueprint["sections"]],
        "based_on": blueprint["papers"], "warning": blueprint.get("warning", ""), "questions": questions,
    }


def publish(client, course_code: str, rows: list[dict]) -> tuple[int, int]:
    """Make Supabase hold exactly these mock papers for the course. Returns (written, removed)."""
    return len(rows), _mirror(client, "mock_papers", "paper_id", course_code, rows)


class PublishedMocks:
    """The mock paper rows last written to Supabase, kept on the laptop for laptop mode."""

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

    def papers(self, course_code: str) -> list[dict]:
        path = self.path(course_code)
        if not path.exists():
            return []
        return sorted(json.loads(path.read_text(encoding="utf-8")), key=lambda r: r["paper_id"])
