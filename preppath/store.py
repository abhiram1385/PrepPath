"""The student's data in Supabase (Phase 4): profile, daily cap, reports, errors;
the course data every signed-in student may read (Phases 5 to 7): topics,
reviewed questions and approved lessons; and each student's own study data
(Phase 7): settings, mastery, practice attempts and lessons read; mock papers and
the student's own mock attempts (Phase 8); and, for admins only, every report,
the error log and daily totals (Phase 9, 0007_phase9_admin.sql); and the student's
saved Ask chats (0009_chat_history.sql).

Every call runs as the signed-in student with the publishable key, so the
database's row-level security decides what each call may read or write (see
supabase/migrations/0001_phase4.sql). The app never holds a key that could
bypass it.

`Store` is the small interface the screens use; `SupabaseStore` is the real one.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from postgrest.types import ReturnMethod

from preppath import alerts, config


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

    def record_answer(self, search_ms: int, answer_ms: int, model_calls: int) -> None: ...

    def topics(self) -> list[dict]: ...

    def questions(self, course_code: str) -> list[dict]: ...

    def lessons(self, course_code: str) -> list[dict]: ...

    def study_settings(self, course_code: str) -> dict | None: ...

    def save_study_settings(self, course_code: str, **fields) -> None: ...

    def mastery(self, course_code: str) -> dict[str, float]: ...

    def save_mastery(self, course_code: str, values: dict[str, float]) -> None: ...

    def save_attempt(self, course_code: str, topic_id: str, question_id: str, kind: str,
                     score: float, self_marked: bool = False, hints_used: int = 0) -> None: ...

    def attempts(self, course_code: str) -> list[dict]: ...

    def lessons_read(self, course_code: str) -> set[str]: ...

    def mark_lesson_read(self, course_code: str, topic_id: str) -> None: ...

    def mock_papers(self, course_code: str) -> list[dict]: ...

    def mock_attempts(self, course_code: str) -> list[dict]: ...

    def start_mock(self, course_code: str, paper_id: str) -> dict: ...

    def save_mock(self, attempt_id: int, **fields) -> None: ...


class ChatHistory(Protocol):
    """The student's saved Ask chats (0009_chat_history.sql; the laptop keeps a local file)."""

    def conversations(self, limit: int = config.CHAT_LIST_ROWS) -> list[dict]: ...

    def conversation(self, conversation_id: int) -> dict | None: ...

    def save_conversation(self, conversation_id: int | None, course_code: str, title: str,
                          messages: list[dict]) -> int: ...

    def delete_conversation(self, conversation_id: int) -> None: ...


class AdminStore(Protocol):
    """What the Admin page uses (Phase 9); the database refuses it for non-admins."""

    def is_admin(self) -> bool: ...

    def admin_reports(self, limit: int = config.ADMIN_ROWS) -> list[dict]: ...

    def handle_report(self, report_id: int, note: str) -> None: ...

    def admin_errors(self, limit: int = config.ADMIN_ROWS) -> list[dict]: ...

    def admin_alerts(self, limit: int = config.ALERT_ROWS) -> list[dict]: ...

    def admin_test_alert(self) -> "alerts.Alert | None": ...

    def alert_result(self, alert_id: int, sent: bool) -> None: ...

    def admin_usage(self, days: int = config.ADMIN_DAYS) -> list[dict]: ...

    def admin_students(self) -> int: ...


UNAVAILABLE = "The PrepPath database could not be reached. Try again in a minute."


class SupabaseStore:
    def __init__(self, client, guest_key: str | None = None):
        self._client = client  # the student's own client from SupabaseAccounts
        # The shared guest account: this browser's key, so its chats are its own (0010).
        self._guest_key = guest_key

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
        """Best effort: a failure to log must never break the page. A logged error
        may be the one that makes an alert due (Phase 11, preppath/alerts.py), which
        is decided and sent in this same request; that never raises either."""
        row = {"kind": kind[:50] or "unknown", "detail": detail[: config.ERROR_DETAIL_MAX_CHARS]}
        try:
            self._client.table("errors").insert(row, returning=ReturnMethod.minimal).execute()
        except Exception:
            return  # nothing logged, so nothing to count
        alerts.after_error(row["kind"], self.alert_due, self.alert_result)

    def alert_due(self, kind: str) -> alerts.Alert | None:
        """Asks the database whether an alert is due; if so it is already recorded (0011)."""
        return alerts.alert_from(self._client.rpc("error_alert", {"kind": kind}).execute().data, kind)

    def alert_result(self, alert_id: int, sent: bool) -> None:
        self._client.rpc("alert_result", {"alert_id": alert_id, "sent": sent}).execute()

    def record_answer(self, search_ms: int, answer_ms: int, model_calls: int) -> None:
        """Best effort, like log_error: adds one answer's model calls and times to
        the student's day (Phase 9 monitoring). Never the question."""
        params = {"search_ms": max(0, min(int(search_ms), config.MONITOR_MAX_MS)),
                  "answer_ms": max(0, min(int(answer_ms), config.MONITOR_MAX_MS)),
                  "model_calls": max(0, min(int(model_calls), config.MONITOR_MAX_CALLS))}
        try:
            self._client.rpc("record_answer", params).execute()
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

    # --- Phase 7: the student's own study data (row-level security: own rows only)

    def study_settings(self, course_code: str) -> dict | None:
        response = self._run(lambda: self._client.table("study_settings").select("*")
                             .eq("course_code", course_code).execute())
        rows = response.data or []
        return rows[0] if rows else None

    def save_study_settings(self, course_code: str, **fields) -> None:
        """Save the student's settings: exam_date (date or ISO text), daily_hours,
        diagnostic_done, focus_topic, and today_date with today_hours (the hours of
        that one day; 0005_hours_today.sql). Fields left out keep their value.

        With the exam date and hours (the setup form) the row is inserted or changed
        (upsert). Other fields alone change the existing row (update): an upsert
        would be refused, because Postgres checks the new row's required columns
        (exam_date, daily_hours) before it finds the existing one. Without a row
        (no setup yet) such an update changes nothing; the plan needs setup anyway."""
        row = {"course_code": course_code,
               **{k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in fields.items()}}
        if "exam_date" in row and "daily_hours" in row:
            self._run(lambda: self._client.table("study_settings")
                      .upsert(row, on_conflict="user_id,course_code", default_to_null=False,
                              returning=ReturnMethod.minimal).execute())
        else:
            changes = {k: v for k, v in row.items() if k != "course_code"}
            self._run(lambda: self._client.table("study_settings")
                      .update(changes, returning=ReturnMethod.minimal)
                      .eq("course_code", course_code).execute())

    def mastery(self, course_code: str) -> dict[str, float]:
        response = self._run(lambda: self._client.table("mastery").select("topic_id,mastery")
                             .eq("course_code", course_code).execute())
        return {r["topic_id"]: float(r["mastery"]) for r in response.data or []}

    def save_mastery(self, course_code: str, values: dict[str, float]) -> None:
        if not values:
            return
        rows = [{"course_code": course_code, "topic_id": t, "mastery": round(float(m), 4)}
                for t, m in values.items()]
        self._run(lambda: self._client.table("mastery")
                  .upsert(rows, on_conflict="user_id,course_code,topic_id",
                          returning=ReturnMethod.minimal).execute())

    def save_attempt(self, course_code: str, topic_id: str, question_id: str, kind: str,
                     score: float, self_marked: bool = False, hints_used: int = 0) -> None:
        self._run(lambda: self._client.table("attempts").insert({
            "course_code": course_code, "topic_id": topic_id, "question_id": question_id,
            "kind": kind, "score": score, "self_marked": self_marked, "hints_used": hints_used,
        }, returning=ReturnMethod.minimal).execute())

    def attempts(self, course_code: str) -> list[dict]:
        response = self._run(lambda: self._client.table("attempts")
                             .select("topic_id,question_id,kind,score,self_marked,hints_used,created_at")
                             .eq("course_code", course_code).order("created_at").execute())
        return response.data or []

    def lessons_read(self, course_code: str) -> set[str]:
        response = self._run(lambda: self._client.table("lesson_reads").select("topic_id")
                             .eq("course_code", course_code).execute())
        return {r["topic_id"] for r in response.data or []}

    def mark_lesson_read(self, course_code: str, topic_id: str) -> None:
        self._run(lambda: self._client.table("lesson_reads")
                  .upsert({"course_code": course_code, "topic_id": topic_id},
                          on_conflict="user_id,course_code,topic_id", ignore_duplicates=True,
                          returning=ReturnMethod.minimal).execute())

    # --- Phase 8: mock papers (read-only) and the student's own attempts

    def mock_papers(self, course_code: str) -> list[dict]:
        response = self._run(lambda: self._client.table("mock_papers").select("*")
                             .eq("course_code", course_code).order("paper_id").execute())
        return response.data or []

    def mock_attempts(self, course_code: str) -> list[dict]:
        response = self._run(lambda: self._client.table("mock_attempts").select("*")
                             .eq("course_code", course_code).order("started_at").execute())
        return response.data or []

    def start_mock(self, course_code: str, paper_id: str) -> dict:
        """A new attempt; the database sets its start time (0006_phase8.sql)."""
        response = self._run(lambda: self._client.table("mock_attempts")
                             .insert({"course_code": course_code, "paper_id": paper_id}).execute())
        rows = response.data or []
        if not rows:
            raise StoreError(UNAVAILABLE)
        return rows[0]

    def save_mock(self, attempt_id: int, **fields) -> None:
        """Change the student's own attempt: ended_early, answers, marks, score,
        max_score, submitted_at (the only columns a student may change)."""
        changes = {k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in fields.items()}
        self._run(lambda: self._client.table("mock_attempts")
                  .update(changes, returning=ReturnMethod.minimal).eq("id", attempt_id).execute())

    # --- Saved Ask chats (0009_chat_history.sql: own rows only, admins included).
    # On the guest account every query also asks for this browser's key (0010), because
    # the database sees all guests as one account.

    def _own(self, query):
        return query.eq("guest_key", self._guest_key) if self._guest_key else query

    def conversations(self, limit: int = config.CHAT_LIST_ROWS) -> list[dict]:
        """The student's chats, newest first: id, course_code, title, updated_at."""
        response = self._run(lambda: self._own(self._client.table("conversations")
                                               .select("id,course_code,title,updated_at"))
                             .order("updated_at", desc=True).limit(limit).execute())
        return response.data or []

    def conversation(self, conversation_id: int) -> dict | None:
        response = self._run(lambda: self._own(self._client.table("conversations")
                                               .select("id,course_code,title,messages")
                                               .eq("id", conversation_id)).execute())
        rows = response.data or []
        return rows[0] if rows else None

    def save_conversation(self, conversation_id: int | None, course_code: str, title: str,
                          messages: list[dict]) -> int:
        """A new chat (no id yet) is added and its id returned; an old one is changed."""
        row = {"title": title, "messages": messages}
        if conversation_id is None:
            new = {"course_code": course_code, **row}
            if self._guest_key:
                new["guest_key"] = self._guest_key
            response = self._run(lambda: self._client.table("conversations").insert(new).execute())
            rows = response.data or []
            if not rows:
                raise StoreError(UNAVAILABLE)
            return int(rows[0]["id"])
        self._run(lambda: self._own(self._client.table("conversations")
                                    .update(row, returning=ReturnMethod.minimal)
                                    .eq("id", conversation_id)).execute())
        return conversation_id

    def delete_conversation(self, conversation_id: int) -> None:
        self._run(lambda: self._own(self._client.table("conversations")
                                    .delete(returning=ReturnMethod.minimal)
                                    .eq("id", conversation_id)).execute())

    # --- Phase 9: admins only (0007_phase9_admin.sql; the database refuses everyone else)

    def is_admin(self) -> bool:
        response = self._run(lambda: self._client.rpc("is_admin").execute())
        return response.data is True

    def admin_reports(self, limit: int = config.ADMIN_ROWS) -> list[dict]:
        """Every student's reports, newest first (an admin sees all; anyone else only their own)."""
        response = self._run(lambda: self._client.table("reports")
                             .select("id,created_at,course_code,question,reply,sources,note,handled_at,handled_note")
                             .order("created_at", desc=True).limit(limit).execute())
        return response.data or []

    def handle_report(self, report_id: int, note: str) -> None:
        changes = {"handled_at": datetime.now(timezone.utc).isoformat(),
                   "handled_note": note.strip()[: config.REPORT_NOTE_MAX_CHARS]}
        response = self._run(lambda: self._client.table("reports").update(changes)
                             .eq("id", report_id).execute())
        if not response.data:  # row-level security: nothing changed for a non-admin
            raise StoreError("Only admins can handle reports.")

    def admin_errors(self, limit: int = config.ADMIN_ROWS) -> list[dict]:
        response = self._run(lambda: self._client.table("errors").select("created_at,kind,detail")
                             .order("created_at", desc=True).limit(limit).execute())
        return response.data or []

    def admin_alerts(self, limit: int = config.ALERT_ROWS) -> list[dict]:
        response = self._run(lambda: self._client.table("alerts")
                             .select("created_at,kind,error_count,window_minutes,status")
                             .order("created_at", desc=True).limit(limit).execute())
        return response.data or []

    def admin_test_alert(self) -> alerts.Alert | None:
        """Records a test alert (admins only); None when today's alerts are used up."""
        response = self._run(lambda: self._client.rpc("admin_test_alert").execute())
        return alerts.alert_from(response.data, config.ALERT_TEST_KIND)

    def admin_usage(self, days: int = config.ADMIN_DAYS) -> list[dict]:
        response = self._run(lambda: self._client.rpc("admin_usage", {"days": days}).execute())
        return response.data or []

    def admin_students(self) -> int:
        response = self._run(lambda: self._client.rpc("admin_students").execute())
        return int(response.data or 0)

    def _run(self, call):
        try:
            self._client.auth.get_session()  # refreshes the token if it is expiring
            return call()
        except Exception as error:
            raise StoreError(UNAVAILABLE) from error
