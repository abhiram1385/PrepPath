"""Laptop mode's store (no login): the course data last published from the laptop,
and one local student's study data in a JSON file under data/ (never committed).

It has the same methods as the Supabase store, so the owner can try the whole
student flow on the laptop, exactly as published, without the app holding any
key. Laptop mode is for the laptop only (PREPPATH_NO_LOGIN=1).
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from preppath import config
from preppath.files import replace_file
from preppath.store import StoreError
from preppath.lessons.publish import PublishedLessons
from preppath.mock.publish import PublishedMocks
from preppath.practice.publish import PublishedQuestions
from preppath.topics.publish import PublishedCopy


class LaptopStore:
    def __init__(self, topics_dir: Path, lessons_dir: Path, practice_dir: Path, study_file: Path,
                 mock_dir: Path | None = None):
        self._topics = PublishedCopy(topics_dir)
        self._mocks = PublishedMocks(mock_dir) if mock_dir else None
        self._lessons = PublishedLessons(lessons_dir)
        self._questions = PublishedQuestions(practice_dir)
        self.study_file = Path(study_file)

    # course data, as published
    def topics(self) -> list[dict]:
        return self._topics.topics()

    def questions(self, course_code: str) -> list[dict]:
        published = self._questions.questions(course_code)
        return published if published is not None else self._topics.questions(course_code)

    def lessons(self, course_code: str) -> list[dict]:
        return self._lessons.lessons(course_code)

    # one local student's study data
    def study_settings(self, course_code: str) -> dict | None:
        return self._read()["settings"].get(course_code)

    def save_study_settings(self, course_code: str, **fields) -> None:
        data = self._read()
        # like the Supabase store: without the setup (exam date and hours) there is no row to change
        if course_code not in data["settings"] and not {"exam_date", "daily_hours"} <= set(fields):
            return
        row = data["settings"].setdefault(course_code, {"course_code": course_code, "diagnostic_done": False,
                                                        "focus_topic": ""})
        row.update({k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in fields.items()})
        self._write(data)

    def mastery(self, course_code: str) -> dict[str, float]:
        return dict(self._read()["mastery"].get(course_code, {}))

    def save_mastery(self, course_code: str, values: dict[str, float]) -> None:
        data = self._read()
        data["mastery"].setdefault(course_code, {}).update({t: round(float(m), 4) for t, m in values.items()})
        self._write(data)

    def save_attempt(self, course_code: str, topic_id: str, question_id: str, kind: str, score: float,
                     self_marked: bool = False, hints_used: int = 0) -> None:
        data = self._read()
        data["attempts"].append({"course_code": course_code, "topic_id": topic_id, "question_id": question_id,
                                 "kind": kind, "score": score, "self_marked": self_marked,
                                 "hints_used": hints_used})
        self._write(data)

    def attempts(self, course_code: str) -> list[dict]:
        return [a for a in self._read()["attempts"] if a["course_code"] == course_code]

    def lessons_read(self, course_code: str) -> set[str]:
        return set(self._read()["reads"].get(course_code, []))

    def mark_lesson_read(self, course_code: str, topic_id: str) -> None:
        data = self._read()
        reads = data["reads"].setdefault(course_code, [])
        if topic_id not in reads:
            reads.append(topic_id)
        self._write(data)

    # mock papers, as published, and the local student's attempts
    def mock_papers(self, course_code: str) -> list[dict]:
        return self._mocks.papers(course_code) if self._mocks else []

    def mock_attempts(self, course_code: str) -> list[dict]:
        return [a for a in self._read()["mocks"] if a["course_code"] == course_code]

    def start_mock(self, course_code: str, paper_id: str) -> dict:
        data = self._read()
        row = {"id": len(data["mocks"]) + 1, "course_code": course_code, "paper_id": paper_id,
               "started_at": datetime.now(timezone.utc).isoformat(), "ended_early": [], "answers": {},
               "marks": {}, "score": None, "max_score": None, "submitted_at": None}
        data["mocks"].append(row)
        self._write(data)
        return dict(row)

    def save_mock(self, attempt_id: int, **fields) -> None:
        data = self._read()
        for row in data["mocks"]:
            if row["id"] == attempt_id:
                row.update({k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in fields.items()})
        self._write(data)

    # the local student's saved Ask chats, like the database's (0009_chat_history.sql)
    def conversations(self, limit: int = config.CHAT_LIST_ROWS) -> list[dict]:
        # newest first, by save order: two quick saves can share a clock time on Windows
        chats = sorted(self._read()["chats"], key=lambda c: c.get("saved", 0), reverse=True)
        return [{k: c[k] for k in ("id", "course_code", "title", "updated_at")} for c in chats[:limit]]

    def conversation(self, conversation_id: int) -> dict | None:
        return next((c for c in self._read()["chats"] if c["id"] == conversation_id), None)

    def save_conversation(self, conversation_id: int | None, course_code: str, title: str,
                          messages: list[dict]) -> int:
        data = self._read()
        now = datetime.now(timezone.utc).isoformat()
        chat = next((c for c in data["chats"] if c["id"] == conversation_id), None)
        if chat is None:
            if len(data["chats"]) >= config.CHAT_MAX_SAVED:
                raise StoreError("Too many saved chats: delete one to start more.")
            chat = {"id": max((c["id"] for c in data["chats"]), default=0) + 1,
                    "course_code": course_code}
            data["chats"].append(chat)
        saved = max((c.get("saved", 0) for c in data["chats"]), default=0) + 1
        chat.update(title=title, messages=messages, updated_at=now, saved=saved)
        self._write(data)
        return chat["id"]

    def delete_conversation(self, conversation_id: int) -> None:
        data = self._read()
        data["chats"] = [c for c in data["chats"] if c["id"] != conversation_id]
        self._write(data)

    def _read(self) -> dict:
        empty = {"settings": {}, "mastery": {}, "attempts": [], "reads": {}, "mocks": [], "chats": []}
        if not self.study_file.exists():
            return empty
        return {**empty, **json.loads(self.study_file.read_text(encoding="utf-8"))}

    def _write(self, data: dict) -> None:
        self.study_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.study_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=1), encoding="utf-8")
        replace_file(temporary, self.study_file)
