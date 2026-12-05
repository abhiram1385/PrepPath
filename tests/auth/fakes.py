"""Stand-ins for Supabase login and the database. Usernames are invented."""

from datetime import datetime, timezone

from preppath.auth.accounts import AuthError, MESSAGES, User
from preppath.store import StoreError, Usage

CODE = "246810"


class FakeAccounts:
    """Accounts with codes and passwords kept in memory."""

    def __init__(self):
        self.passwords: dict[str, str] = {}
        self.codes: dict[str, str] = {}
        self.sent: list[str] = []
        self.signed_in: User | None = None
        self.client = object()  # passed to the (fake) store
        self.alive = True  # False: Supabase no longer knows the session

    def send_code(self, email):
        self.sent.append(email)
        self.codes[email] = CODE

    def verify_code(self, email, code):
        if self.codes.get(email) != code:
            raise AuthError(MESSAGES["otp_expired"])
        del self.codes[email]
        self.signed_in = User("id-" + email, email)
        return self.signed_in

    def set_password(self, password):
        if self.signed_in is None:
            raise AuthError(MESSAGES["session_not_found"])
        self.passwords[self.signed_in.email] = password

    def sign_in(self, email, password):
        if self.passwords.get(email) != password:
            raise AuthError(MESSAGES["invalid_credentials"])
        self.signed_in = User("id-" + email, email)
        return self.signed_in

    def sign_out(self):
        self.signed_in = None

    def current_user(self):
        return self.signed_in if self.alive else None


class FakeStore:
    def __init__(self, cap=3, fail=False):
        self.cap, self.fail = cap, fail
        self.used = 0
        self.students: list[str] = []
        self.reports: list[tuple] = []
        self.errors: list[tuple] = []
        self.settings: dict = {}
        self.mastery_values: dict = {}
        self.attempt_rows: list[dict] = []
        self.reads: dict = {}

    def save_student(self, username):
        self.students.append(username)

    def use_message(self):
        if self.fail:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        if self.used >= self.cap:
            return Usage(False, self.cap, self.cap)
        self.used += 1
        return Usage(True, self.used, self.cap)

    def save_report(self, course_code, question, reply, sources, note):
        self.reports.append((course_code, question, reply, sources, note))

    def log_error(self, kind, detail):
        self.errors.append((kind, detail))

    def record_answer(self, search_ms, answer_ms, model_calls):
        self.__dict__.setdefault("answers", []).append((search_ms, answer_ms, model_calls))

    topic_rows: list = []  # set by a test; the course data every student reads
    question_rows: list = []
    lesson_rows: list = []

    def topics(self):
        if self.fail:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        return self.topic_rows

    def questions(self, course_code):
        return [q for q in self.question_rows if q["course_code"] == course_code]

    def lessons(self, course_code):
        return [r for r in self.lesson_rows if r["course_code"] == course_code]

    # Phase 7: one student's study data, kept in memory
    def study_settings(self, course_code):
        if self.fail:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        return self.settings.get(course_code)

    def save_study_settings(self, course_code, **fields):
        # like the real store: without the setup (exam date and hours) there is no row to change
        if course_code not in self.settings and not {"exam_date", "daily_hours"} <= set(fields):
            return
        row = self.settings.setdefault(course_code, {"course_code": course_code, "diagnostic_done": False,
                                                     "focus_topic": ""})
        row.update({k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in fields.items()})

    def mastery(self, course_code):
        return dict(self.mastery_values.get(course_code, {}))

    def save_mastery(self, course_code, values):
        self.mastery_values.setdefault(course_code, {}).update(values)

    def save_attempt(self, course_code, topic_id, question_id, kind, score, self_marked=False, hints_used=0):
        self.attempt_rows.append({"course_code": course_code, "topic_id": topic_id, "question_id": question_id,
                                  "kind": kind, "score": score, "self_marked": self_marked,
                                  "hints_used": hints_used})

    def attempts(self, course_code):
        return [a for a in self.attempt_rows if a["course_code"] == course_code]

    def lessons_read(self, course_code):
        return set(self.reads.get(course_code, set()))

    def mark_lesson_read(self, course_code, topic_id):
        self.reads.setdefault(course_code, set()).add(topic_id)

    # Phase 8: published mock papers and one student's attempts
    mock_rows: list = []  # set by a test
    now = None  # the database clock for a new attempt (a test may set it); None = the real time

    def mock_papers(self, course_code):
        return [r for r in self.mock_rows if r["course_code"] == course_code]

    def mock_attempts(self, course_code):
        return [dict(a) for a in getattr(self, "mock_attempt_rows", []) if a["course_code"] == course_code]

    def start_mock(self, course_code, paper_id):
        rows = self.__dict__.setdefault("mock_attempt_rows", [])
        started = self.now or datetime.now(timezone.utc)
        row = {"id": len(rows) + 1, "course_code": course_code, "paper_id": paper_id,
               "started_at": started.isoformat(), "ended_early": [], "answers": {}, "marks": {},
               "score": None, "max_score": None, "submitted_at": None}
        rows.append(row)
        return dict(row)

    def save_mock(self, attempt_id, **fields):
        # like the database: the student may change only these columns (0006_phase8.sql)
        allowed = {"ended_early", "answers", "marks", "score", "max_score", "submitted_at"}
        if set(fields) - allowed:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        for row in getattr(self, "mock_attempt_rows", []):
            if row["id"] == attempt_id:
                row.update({k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in fields.items()})

    # Saved Ask chats, kept in memory like the database's own rows (0009_chat_history.sql);
    # on the guest account, only this browser's (0010_guest_chats.sql)
    guest_key = None

    def _own_chats(self):
        return [c for c in self.__dict__.setdefault("chats", []) if c.get("guest_key") == self.guest_key]

    def conversations(self, limit=30):
        if self.fail:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        chats = sorted(self._own_chats(), key=lambda c: c["updated_at"], reverse=True)
        return [{k: c[k] for k in ("id", "course_code", "title", "updated_at")} for c in chats[:limit]]

    def conversation(self, conversation_id):
        return next((dict(c) for c in self._own_chats() if c["id"] == conversation_id), None)

    def save_conversation(self, conversation_id, course_code, title, messages):
        import json
        chats = self.__dict__.setdefault("chats", [])
        json.dumps(messages)  # the database takes JSON only
        clock = self.__dict__["clock"] = self.__dict__.get("clock", 0) + 1
        chat = next((c for c in self._own_chats() if c["id"] == conversation_id), None)
        if chat is None:
            chat = {"id": max((c["id"] for c in chats), default=0) + 1, "course_code": course_code,
                    "guest_key": self.guest_key}
            chats.append(chat)
        chat.update(title=title, messages=messages, updated_at=f"2026-12-05T10:{clock:02d}:00+00:00")
        return chat["id"]

    def delete_conversation(self, conversation_id):
        mine = {c["id"] for c in self._own_chats()}
        self.chats = [c for c in self.__dict__.setdefault("chats", []) if not (c["id"] == conversation_id
                                                                            and c["id"] in mine)]

    # Phase 9: admins only, like the database (0007_phase9_admin.sql)
    admin = False  # a test sets it for an admin account
    error_rows: list = []  # the error log as an admin reads it (set by a test)
    usage_rows: list = []  # daily totals (set by a test)
    student_count = 0

    def _admin_only(self):
        if not self.admin:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")

    def is_admin(self):
        if self.fail:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        return self.admin

    def admin_reports(self, limit=200):
        handled = self.__dict__.setdefault("handled", {})
        rows = [{"id": i, "created_at": f"2026-12-03T10:{i:02d}:00+00:00", "course_code": c, "question": q,
                 "reply": r, "sources": s, "note": n,
                 "handled_at": handled.get(i, (None, ""))[0], "handled_note": handled.get(i, (None, ""))[1]}
                for i, (c, q, r, s, n) in enumerate(self.reports, 1)]
        return list(reversed(rows))[:limit]  # newest first; a non-admin would see only their own

    def handle_report(self, report_id, note):
        self._admin_only()
        self.__dict__.setdefault("handled", {})[report_id] = ("2026-12-03T11:00:00+00:00", note.strip())

    def admin_errors(self, limit=200):
        self._admin_only()
        return self.error_rows[:limit]

    def admin_usage(self, days=14):
        self._admin_only()
        return self.usage_rows

    def admin_students(self):
        self._admin_only()
        return self.student_count

    alert_rows: list = []  # the alerts as an admin reads them (set by a test)
    test_alerts_left = 6  # how many test alerts today's cap still allows

    def admin_alerts(self, limit=30):
        self._admin_only()
        return self.alert_rows[:limit]

    def admin_test_alert(self):
        from preppath.alerts import Alert
        self._admin_only()
        if self.test_alerts_left <= 0:
            return None
        self.test_alerts_left -= 1
        return Alert(99, "test", 0, 15)

    def alert_result(self, alert_id, sent):
        self.__dict__.setdefault("alert_results", []).append((alert_id, sent))
