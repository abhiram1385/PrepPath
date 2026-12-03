"""The student's data in Supabase (Phase 4): profile, daily cap, reports, errors;
and the course data every signed-in student may read (Phase 5): topics and
reviewed past-paper questions.

Every call runs as the signed-in student with the publishable key, so the
database's row-level security decides what each call may read or write (see
supabase/migrations/0001_phase4.sql). The app never holds a key that could
bypass it.

`Store` is the small interface the screens use; `SupabaseStore` is the real one.
"""

from dataclasses import dataclass
from typing import Protocol

from postgrest.types import ReturnMethod

from preppath import config


class StoreError(Exception):
    """A database call failed. The message is safe to show to the student."""


@dataclass(frozen=True)
class Usage:
    allowed: bool
    used: int
    cap: int


class Store(Protocol):
    def save_student(self, username: str) -> None: ...

    def use_message(self) -> Usage: ...

    def save_report(self, course_code: str, question: str, reply: str, sources: str,
                    note: str) -> None: ...

    def log_error(self, kind: str, detail: str) -> None: ...

    def topics(self) -> list[dict]: ...

    def questions(self, course_code: str) -> list[dict]: ...

    def lessons(self, course_code: str) -> list[dict]: ...


UNAVAILABLE = "The PrepPath database could not be reached. Try again in a minute."


class SupabaseStore:
    def __init__(self, client):
        self._client = client  # the student's own client from SupabaseAccounts

    def save_student(self, username: str) -> None:
        self._run(lambda: self._client.table("students")
                  .upsert({"username": username}, on_conflict="user_id").execute())

    def use_message(self) -> Usage:
        response = self._run(lambda: self._client.rpc("use_message").execute())
        rows = response.data or []
        if not rows:
            raise StoreError(UNAVAILABLE)
        row = rows[0]
        return Usage(bool(row["allowed"]), int(row["used"]), int(row["cap"]))

    def save_report(self, course_code: str, question: str, reply: str, sources: str,
                    note: str) -> None:
        row = {
            "course_code": course_code,
            "question": question[: config.MAX_QUESTION_CHARS],
            "reply": reply[:8000],
            "sources": sources[:2000],
            "note": note.strip()[: config.REPORT_NOTE_MAX_CHARS],
        }
        # Minimal return: the row is written but not read back.
        self._run(lambda: self._client.table("reports")
                  .insert(row, returning=ReturnMethod.minimal).execute())

    def log_error(self, kind: str, detail: str) -> None:
        """Best effort: a failure to log must never break the page."""
        row = {"kind": kind[:50] or "unknown", "detail": detail[: config.ERROR_DETAIL_MAX_CHARS]}
        try:
            self._client.table("errors").insert(row, returning=ReturnMethod.minimal).execute()
        except Exception:
            pass

    def topics(self) -> list[dict]:
        """Every course's reviewed topics (a few dozen rows per course)."""
        response = self._run(lambda: self._client.table("topics").select("*")
                             .order("course_code").order("study_order").execute())
        return response.data or []

    def questions(self, course_code: str) -> list[dict]:
        response = self._run(lambda: self._client.table("questions").select("*")
                             .eq("course_code", course_code).order("question_id").execute())
        return response.data or []

    def lessons(self, course_code: str) -> list[dict]:
        """The course's approved lessons (one row per topic and version)."""
        response = self._run(lambda: self._client.table("lessons").select("*")
                             .eq("course_code", course_code).order("lesson_id").execute())
        return response.data or []

    def _run(self, call):
        try:
            self._client.auth.get_session()  # refreshes the token if it is expiring
            return call()
        except Exception as error:
            raise StoreError(UNAVAILABLE) from error
