import re
import types
import unittest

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
        self.calls.append(("rpc", (name,), {}))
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


if __name__ == "__main__":
    unittest.main()
