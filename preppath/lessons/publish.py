"""Write a course's approved lessons to Supabase (laptop only).

The rows go to the table in supabase/migrations/0003_phase6.sql, which signed-in
students can read but not change. Writing needs the Supabase secret key, kept in
the laptop's .env and read by scripts/lessons.py only (a test checks that the app
never mentions it).

Only lessons the owner approved, for topics in the reviewed graph, are written.
Rows of the course that are no longer approved are removed, so Supabase mirrors
the laptop. A copy of the written rows is kept on the laptop for laptop mode.
"""

import json
from pathlib import Path

from preppath.files import replace_file
from preppath.lessons.lesson import APPROVED, Lesson
from preppath.topics.publish import _mirror


def lesson_rows(lessons: list[Lesson], topic_ids: set[str]) -> list[dict]:
    return [{
        "course_code": item.course_code,
        "lesson_id": f"{item.topic_id}.{item.version}",
        "topic_id": item.topic_id,
        "version": item.version,
        "content": item.content,
        "passages": item.passages,
        "model": item.model,
        "generated": item.generated,
    } for item in lessons
        if item.status == APPROVED and item.content and item.topic_id in topic_ids]


def publish(client, course_code: str, rows: list[dict]) -> tuple[int, int]:
    """Make Supabase hold exactly these lessons for the course. Returns (written, removed)."""
    return len(rows), _mirror(client, "lessons", "lesson_id", course_code, rows)


class PublishedLessons:
    """The lesson rows last written to Supabase, kept on the laptop, so laptop mode
    shows lessons exactly as students see them. Same method as the store's."""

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

    def lessons(self, course_code: str) -> list[dict]:
        path = self.path(course_code)
        if not path.exists():
            return []
        return sorted(json.loads(path.read_text(encoding="utf-8")), key=lambda r: r["lesson_id"])
