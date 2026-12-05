import re
import types
import unittest

from postgrest.types import ReturnMethod

from preppath import config
from preppath.store import StoreError, SupabaseStore, Usage

MIGRATION = config.ROOT / "supabase" / "migrations" / "0001_phase4.sql"


class Query:
    """Records a postgrest call chain and returns `data` on execute()."""

    def __init__(self, client, data):
        self.client, self.data = client, data

    def __getattr__(self, name):
        def step(*args, **kwargs):
            self.client.calls.append((name, args, kwargs))
            return self
        return step

    def execute(self):
        if self.client.fail:
            raise ConnectionError("down")
        return types.SimpleNamespace(data=self.data)


class FakeClient:
    def __init__(self, data=None, fail=False):
        self.data, self.fail, self.calls = data, fail, []
        self.auth = types.SimpleNamespace(get_session=lambda: None)

    def table(self, name):
        self.calls.append(("table", (name,), {}))
        return Query(self, self.data)

    def rpc(self, name, *args):
        self.calls.append(("rpc", (name, *args), {}))
        return Query(self, self.data)


class StoreTest(unittest.TestCase):
    def test_use_message(self):
        client = FakeClient([{"allowed": True, "used": 4, "cap": 30}])
        self.assertEqual(SupabaseStore(client).use_message(), Usage(True, 4, 30))
        self.assertEqual(client.calls[0], ("rpc", ("use_message",), {}))

    def test_rows_are_trimmed_and_never_carry_a_user_id(self):
        client = FakeClient([])
        store = SupabaseStore(client)
        store.save_student("abcd24")
        store.save_report("XY101", "q" * 5000, "r", "s", "  " + "n" * 5000)
        inserted = [args[0] for name, args, _ in client.calls if name in ("upsert", "insert")]
        self.assertEqual(inserted[0], {"username": "abcd24"})
        self.assertEqual(len(inserted[1]["question"]), config.MAX_QUESTION_CHARS)
        self.assertEqual(len(inserted[1]["note"]), config.REPORT_NOTE_MAX_CHARS)
        self.assertTrue(all("user_id" not in row for row in inserted))  # the database fills it

    def test_topics_questions_and_lessons_are_read_not_written(self):
        client = FakeClient([{"topic_id": "rain"}])
        store = SupabaseStore(client)
        self.assertEqual(store.topics(), [{"topic_id": "rain"}])
        self.assertEqual(store.questions("XY101"), [{"topic_id": "rain"}])
        self.assertEqual(store.lessons("XY101"), [{"topic_id": "rain"}])
        names = [name for name, _, _ in client.calls]
        self.assertEqual(names.count("select"), 3)
        self.assertFalse({"insert", "upsert", "update", "delete"} & set(names))
        self.assertIn(("eq", ("course_code", "XY101"), {}), client.calls)

    def test_study_data_rows_and_no_user_id_from_the_app(self):
        from datetime import date
        client = FakeClient([{"topic_id": "rain", "mastery": 0.5}])
        store = SupabaseStore(client)
        self.assertEqual(store.mastery("XY101"), {"rain": 0.5})
        store.save_study_settings("XY101", exam_date=date(2026, 12, 20), daily_hours=2.5)
        store.save_mastery("XY101", {"rain": 0.65432})
        store.save_mastery("XY101", {})  # nothing to write: no call
        store.save_attempt("XY101", "rain", "rain-g1", "practice", 1.0, hints_used=2)
        store.mark_lesson_read("XY101", "rain")
        written = [(name, args, kwargs) for name, args, kwargs in client.calls if name in ("upsert", "insert")]
        settings, mastery_rows, attempt, read = (args[0] for _, args, _ in written)
        self.assertEqual(settings, {"course_code": "XY101", "exam_date": "2026-12-20", "daily_hours": 2.5})
        self.assertFalse(written[0][2]["default_to_null"])  # fields left out keep their value
        self.assertEqual(mastery_rows, [{"course_code": "XY101", "topic_id": "rain", "mastery": 0.6543}])
        self.assertEqual((attempt["kind"], attempt["hints_used"], attempt["self_marked"]), ("practice", 2, False))
        self.assertTrue(written[3][2]["ignore_duplicates"])
        for row in (settings, *mastery_rows, attempt, read):
            self.assertNotIn("user_id", row)  # the database fills it from the login

    def test_a_partial_settings_change_is_an_update_not_an_upsert(self):
        # An upsert of only diagnostic_done is refused by Postgres (exam_date and
        # daily_hours are NOT NULL in the row it would insert): found on the deployed app.
        client = FakeClient([])
        SupabaseStore(client).save_study_settings("XY101", diagnostic_done=True, focus_topic="")
        names = [name for name, _, _ in client.calls]
        self.assertNotIn("upsert", names)
        update = next(args for name, args, _ in client.calls if name == "update")
        self.assertEqual(update[0], {"diagnostic_done": True, "focus_topic": ""})
        self.assertIn(("eq", ("course_code", "XY101"), {}), client.calls)  # row-level security adds the user

    def test_failures(self):
        with self.assertRaises(StoreError):
            SupabaseStore(FakeClient(fail=True)).use_message()
        with self.assertRaises(StoreError):
            SupabaseStore(FakeClient([])).use_message()
        SupabaseStore(FakeClient(fail=True)).log_error("search", "x")  # never raises


    def test_mock_papers_and_attempts(self):
        from datetime import datetime, timezone
        client = FakeClient([{"id": 7, "paper_id": "XY101-endsem-1", "started_at": "2026-12-03T09:00:00+00:00"}])
        store = SupabaseStore(client)
        self.assertEqual(store.mock_papers("XY101")[0]["paper_id"], "XY101-endsem-1")
        self.assertEqual(store.mock_attempts("XY101")[0]["id"], 7)
        self.assertEqual(store.start_mock("XY101", "XY101-endsem-1")["id"], 7)
        store.save_mock(7, answers={"tf1": 0}, submitted_at=datetime(2026, 12, 3, 10, tzinfo=timezone.utc))
        inserted = next(args[0] for name, args, _ in client.calls if name == "insert")
        # the student names only the paper: the database sets user_id and the start time
        self.assertEqual(inserted, {"course_code": "XY101", "paper_id": "XY101-endsem-1"})
        updated = next(args[0] for name, args, _ in client.calls if name == "update")
        self.assertEqual(updated, {"answers": {"tf1": 0}, "submitted_at": "2026-12-03T10:00:00+00:00"})
        self.assertIn(("eq", ("id", 7), {}), client.calls)
        with self.assertRaises(StoreError):
            SupabaseStore(FakeClient([])).start_mock("XY101", "XY101-endsem-1")


    def test_admin_calls(self):
        self.assertTrue(SupabaseStore(FakeClient(True)).is_admin())
        self.assertFalse(SupabaseStore(FakeClient(False)).is_admin())
        self.assertFalse(SupabaseStore(FakeClient(None)).is_admin())
        client = FakeClient([{"id": 3, "question": "q"}])
        store = SupabaseStore(client)
        self.assertEqual(store.admin_reports()[0]["id"], 3)
        self.assertIn(("order", ("created_at",), {"desc": True}), client.calls)
        self.assertIn(("limit", (config.ADMIN_ROWS,), {}), client.calls)
        store.handle_report(3, "  fixed the chunk  " + "x" * 2000)
        update = next(args[0] for name, args, _ in client.calls if name == "update")
        self.assertEqual(set(update), {"handled_at", "handled_note"})  # the only columns admins may change
        self.assertEqual(len(update["handled_note"]), config.REPORT_NOTE_MAX_CHARS)
        self.assertTrue(update["handled_note"].startswith("fixed the chunk"))
        self.assertIn(("eq", ("id", 3), {}), client.calls)
        with self.assertRaises(StoreError):  # row-level security changed nothing: not an admin
            SupabaseStore(FakeClient([])).handle_report(3, "x")
        self.assertEqual(SupabaseStore(FakeClient(7)).admin_students(), 7)
        rows = [{"day": "2026-12-03", "students": 2, "messages": 9}]
        self.assertEqual(SupabaseStore(FakeClient(rows)).admin_usage(), rows)
        with self.assertRaises(StoreError):
            SupabaseStore(FakeClient(fail=True)).admin_errors()


class MonitoringTest(unittest.TestCase):
    """0008: each answer adds its model calls and times to the student's own day."""

    def setUp(self):
        self.sql = (config.ROOT / "supabase" / "migrations" / "0008_phase9_monitoring.sql").read_text(
            encoding="utf-8")

    def test_record_answer_caps_the_numbers_and_never_fails_the_page(self):
        client = FakeClient([])
        SupabaseStore(client).record_answer(-5, 10**9, 99)
        self.assertIn(("rpc", ("record_answer", {"search_ms": 0, "answer_ms": config.MONITOR_MAX_MS,
                                                 "model_calls": config.MONITOR_MAX_CALLS}), {}), client.calls)
        SupabaseStore(FakeClient(fail=True)).record_answer(1, 1, 1)  # no exception: best effort

    def test_access(self):
        body = self.sql.split("function public.record_answer")[1].split("$$;")[0]
        self.assertIn("student uuid := auth.uid();", body)
        self.assertIn("if student is null then", body)
        self.assertIn("values (student, today,", body)  # only the caller's own row
        self.assertIn("revoke execute on function public.record_answer(integer, integer, integer) from public, anon;",
                      self.sql)
        self.assertNotRegex(self.sql, r"grant [^;]* to anon")
        self.assertNotRegex(self.sql, r"grant (insert|update|delete)[^;]*usage")  # still no direct writes
        usage = self.sql.split("create function public.admin_usage")[1].split("$$;")[0]
        self.assertIn("if not public.is_admin() then", usage)
        self.assertLess(self.sql.index("drop function if exists public.admin_usage(integer);"),
                        self.sql.index("create function public.admin_usage"))
        self.assertEqual(self.sql.count("security definer"), 2)
        self.assertEqual(self.sql.count("set search_path = ''"), 2)
        self.assertNotIn("question", self.sql.split("-- ")[0] + body)  # never the question text

    def test_limits_match_config(self):
        self.assertIn(f"max_ms constant integer := {config.MONITOR_MAX_MS};", self.sql)
        self.assertIn(f"max_calls constant integer := {config.MONITOR_MAX_CALLS};", self.sql)
        self.assertEqual(self.sql.count(f"at time zone '{config.DAY_TIMEZONE}'"), 2)


class AdminMigrationTest(unittest.TestCase):
    """0007: only admins read every report and the error log, and nobody can make themselves admin."""

    def setUp(self):
        self.sql = (config.ROOT / "supabase" / "migrations" / "0007_phase9_admin.sql").read_text(encoding="utf-8")

    def test_access(self):
        self.assertIn("alter table public.admins enable row level security;", self.sql)
        self.assertNotRegex(self.sql, r"grant [^;]*public\.admins[^;]* to")  # no one may add themselves
        self.assertNotRegex(self.sql, r"grant [^;]* to anon")
        self.assertNotRegex(self.sql, r"policy [^;]* to (public|anon)")
        self.assertIn("grant update (handled_at, handled_note) on public.reports to authenticated;", self.sql)
        self.assertEqual(self.sql.count("using ((select public.is_admin()))"), 3)  # reports read, update; errors read
        for function in ("admin_usage", "admin_students"):
            body = self.sql.split(f"function public.{function}")[1].split("$$;")[0]
            self.assertIn("if not public.is_admin() then", body)
        self.assertEqual(self.sql.count("security definer"), 3)
        self.assertEqual(self.sql.count("set search_path = ''"), 3)

    def test_limits_match_config(self):
        self.assertIn(f"char_length(handled_note) <= {config.REPORT_NOTE_MAX_CHARS}", self.sql)
        self.assertIn(f"at time zone '{config.DAY_TIMEZONE}'", self.sql)


class MockMigrationTest(unittest.TestCase):
    """0006: students read the papers; each changes only their own attempt, never its start time."""

    def setUp(self):
        self.sql = (config.ROOT / "supabase" / "migrations" / "0006_phase8.sql").read_text(encoding="utf-8")

    def test_access(self):
        for table in ("mock_papers", "mock_attempts"):
            self.assertIn(f"alter table public.{table} enable row level security;", self.sql)
        self.assertNotRegex(self.sql, r"grant [^;]* to anon")
        self.assertIn("grant select on public.mock_papers to authenticated;", self.sql)
        self.assertNotRegex(self.sql, r"grant (insert|update|delete)[^;]*mock_papers to authenticated")
        self.assertIn("grant insert (course_code, paper_id) on public.mock_attempts to authenticated;", self.sql)
        update = re.search(r"grant update \(([^)]*)\) on public.mock_attempts", self.sql).group(1)
        self.assertNotIn("started_at", update)
        self.assertNotIn("user_id", update)
        self.assertNotRegex(self.sql, r"grant [^;]*mock_attempts[^;]* to service_role")  # laptop scripts never read them
        self.assertEqual(self.sql.count("(select auth.uid()) = user_id"), 4)

    def test_the_fake_store_allows_the_same_columns(self):
        from tests.auth.fakes import FakeStore
        update = re.search(r"grant update \(([^)]*)\) on public.mock_attempts", self.sql).group(1)
        store = FakeStore()
        attempt = store.start_mock("XY101", "p")
        store.save_mock(attempt["id"], **{c.strip(): None for c in update.split(",")})
        with self.assertRaises(StoreError):
            store.save_mock(attempt["id"], started_at="2026-12-03T00:00:00+00:00")


class MigrationTest(unittest.TestCase):
    """The database enforces some of config.py's values; they must agree."""

    def setUp(self):
        self.sql = MIGRATION.read_text(encoding="utf-8")

    def test_cap_and_timezone_match_config(self):
        self.assertRegex(self.sql, rf"daily_cap constant integer := {config.DAILY_MESSAGE_CAP};")
        self.assertIn(f"at time zone '{config.DAY_TIMEZONE}'", self.sql)

    def test_username_and_domain_rules_match_config(self):
        pattern = config.USERNAME_PATTERN
        self.assertIn(f"'^{pattern}$'", self.sql)
        domain = re.escape(config.ALLOWED_EMAIL_DOMAIN).replace("\\.", "\\.")
        self.assertIn(f"'^{pattern}@{domain}$'", self.sql)
        self.assertIn(f"'@{config.ALLOWED_EMAIL_DOMAIN}'", self.sql)

    def test_text_limits_match_config(self):
        self.assertIn(f"char_length(question) <= {config.MAX_QUESTION_CHARS}", self.sql)
        self.assertIn(f"char_length(note) <= {config.REPORT_NOTE_MAX_CHARS}", self.sql)
        self.assertIn(f"char_length(detail) <= {config.ERROR_DETAIL_MAX_CHARS}", self.sql)

    def test_every_table_has_row_level_security_and_no_access_for_visitors(self):
        tables = re.findall(r"create table if not exists (public\.\w+)", self.sql)
        self.assertEqual(len(tables), 4)
        for table in tables:
            with self.subTest(table=table):
                self.assertIn(f"alter table {table} enable row level security;", self.sql)
        self.assertNotRegex(self.sql, r"grant [^;]* to anon")
        self.assertNotRegex(self.sql, r"policy [^;]* to (public|anon)")
        self.assertNotIn("security definer", self.sql.split("hook_iitk_only")[1])


class ConversationStoreTest(unittest.TestCase):
    """Saved Ask chats: the student's own rows; the database fills in who and when."""

    def test_list_open_add_change_delete(self):
        client = FakeClient([{"id": 7, "course_code": "XY101", "title": "t", "messages": []}])
        store = SupabaseStore(client)
        self.assertEqual(store.conversations(5)[0]["id"], 7)
        self.assertIn(("select", ("id,course_code,title,updated_at",), {}), client.calls)
        self.assertIn(("order", ("updated_at",), {"desc": True}), client.calls)
        self.assertIn(("limit", (5,), {}), client.calls)
        self.assertEqual(store.conversation(7)["title"], "t")
        self.assertEqual(store.save_conversation(None, "XY101", "t", [{"role": "student"}]), 7)
        self.assertEqual(store.save_conversation(7, "XY101", "t2", []), 7)
        store.delete_conversation(7)
        written = [(name, args[0]) for name, args, _ in client.calls if name in ("insert", "update")]
        self.assertEqual(written, [("insert", {"course_code": "XY101", "title": "t", "messages": [{"role": "student"}]}),
                                   ("update", {"title": "t2", "messages": []})])  # never user_id or times
        self.assertIn(("delete", (), {"returning": ReturnMethod.minimal}), client.calls)
        self.assertEqual(sum(1 for c in client.calls if c == ("eq", ("id", 7), {})), 3)

    def test_failures_are_plain_store_errors(self):
        store = SupabaseStore(FakeClient(fail=True))
        for call in (lambda: store.conversations(), lambda: store.conversation(1),
                     lambda: store.save_conversation(None, "XY101", "t", []), lambda: store.delete_conversation(1)):
            with self.assertRaises(StoreError):
                call()
        with self.assertRaises(StoreError):  # a new chat that came back without its id
            SupabaseStore(FakeClient([])).save_conversation(None, "XY101", "t", [])


class GuestConversationStoreTest(unittest.TestCase):
    """The shared guest account: every chat query also asks for this browser's key (0010)."""

    KEY = "k" * 32

    def test_every_query_asks_for_the_key_and_new_chats_carry_it(self):
        client = FakeClient([{"id": 7, "course_code": "XY101", "title": "t", "messages": []}])
        store = SupabaseStore(client, guest_key=self.KEY)
        store.conversations(5)
        store.conversation(7)
        store.save_conversation(None, "XY101", "t", [])
        store.save_conversation(7, "XY101", "t2", [])
        store.delete_conversation(7)
        self.assertEqual(sum(1 for c in client.calls if c == ("eq", ("guest_key", self.KEY), {})), 4)
        inserted = next(args[0] for name, args, _ in client.calls if name == "insert")
        self.assertEqual(inserted["guest_key"], self.KEY)
        updated = next(args[0] for name, args, _ in client.calls if name == "update")
        self.assertNotIn("guest_key", updated)  # a chat never moves to another guest

    def test_students_are_asked_for_no_key(self):
        client = FakeClient([{"id": 7}])
        store = SupabaseStore(client)
        store.conversations()
        store.save_conversation(None, "XY101", "t", [])
        self.assertFalse([c for c in client.calls if c[0] == "eq" and c[1][0] == "guest_key"])


class GuestMigrationTest(unittest.TestCase):
    def setUp(self):
        self.sql = (config.ROOT / "supabase" / "migrations" / "0010_guest_chats.sql").read_text(encoding="utf-8")

    def test_the_key_is_given_on_insert_only_and_the_limit_is_per_guest(self):
        self.assertEqual(re.findall(r"grant [^;]*;", self.sql),
                         ["grant insert (course_code, title, messages, guest_key) on public.conversations "
                          "to authenticated;"])
        self.assertIn("guest_key is not distinct from new.guest_key) >= 500 then", self.sql)
        self.assertEqual(config.CHAT_MAX_SAVED, 500)
        self.assertNotIn("security definer", self.sql)
        self.assertNotRegex(self.sql, r"(?i)(drop table|delete from|truncate)")


class ChatMigrationTest(unittest.TestCase):
    """0009: each student reads, changes and deletes only their own chats; nobody else gets them."""

    def setUp(self):
        self.sql = (config.ROOT / "supabase" / "migrations" / "0009_chat_history.sql").read_text(encoding="utf-8")

    def test_access(self):
        self.assertIn("alter table public.conversations enable row level security;", self.sql)
        self.assertIn("revoke all on public.conversations from anon, authenticated, service_role;", self.sql)
        grants = re.findall(r"grant [^;]*;", self.sql)
        self.assertEqual(grants, [
            "grant select, delete on public.conversations to authenticated;",
            "grant insert (course_code, title, messages) on public.conversations to authenticated;",
            "grant update (title, messages) on public.conversations to authenticated;"])
        self.assertEqual(self.sql.count("(select auth.uid()) = user_id"), 5)
        for policy in ("read own", "add own", "change own", "remove own"):
            self.assertIn(f'create policy "{policy}" on public.conversations', self.sql)
        self.assertNotIn("security definer", self.sql)

    def test_limits_match_config(self):
        self.assertIn(f">= {config.CHAT_MAX_SAVED} then", self.sql)
        self.assertGreaterEqual(200, config.CHAT_TITLE_CHARS)  # title check: at most 200 characters
        self.assertIn("char_length(title) between 1 and 200", self.sql)


if __name__ == "__main__":
    unittest.main()
