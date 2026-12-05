"""The real check needs Supabase; here it runs against stand-in databases to
show that it catches leaks and passes a database that refuses them."""

import types
import unittest

from scripts import check_supabase

USERS = [("aaaa24@iitk.ac.in", "pw a"), ("bbbb24@iitk.ac.in", "pw b")]


class Refused(Exception):
    pass


class Chain:
    def __init__(self, db, me, table=None, action=None):
        self.db, self.me, self.table, self.action, self.filters = db, me, table, action, {}

    def select(self, *args):
        self.action = "select"
        return self

    def insert(self, row, **kwargs):
        self.action, self.row = "insert", row
        return self

    def upsert(self, row, **kwargs):
        self.action, self.row = "upsert", row
        return self

    def update(self, row):
        self.action, self.row = "update", row
        return self

    def delete(self):
        self.action = "delete"
        return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def neq(self, column, value):
        return self

    def execute(self):
        return types.SimpleNamespace(data=self.db.handle(self))


class Leaky:
    """Lets everyone do everything: every check should fail."""

    def handle(self, query):
        if query.action == "rpc":
            return [{"allowed": True, "used": 1, "cap": 30}]
        if query.action == "select":
            return [{"user_id": "someone-else", "id": 1}]
        return [{"user_id": "someone-else", "id": 1}]


class Strict:
    """Behaves like the migration: own rows only, visitors get nothing."""

    def handle(self, query):
        me, action = query.me, query.action
        if action == "rpc":
            if me is None or query.table.startswith("admin_"):
                raise Refused()  # admins only (0007_phase9_admin.sql)
            if query.table == "is_admin":
                return False
            if query.table == "error_alert":
                return []  # no errors of that kind, so no alert (0011_alerts.sql)
            return [{"allowed": True, "used": 1, "cap": 30}]
        if query.table == "admins":
            if action == "select":
                return []
            raise Refused()  # no grant to anyone
        if me is None:
            if action == "select":
                return []
            raise Refused()
        if query.table == "errors" and action == "select":
            raise Refused()
        if query.table == "alerts":
            if action == "select":
                return []  # admins only (0011_alerts.sql)
            raise Refused()
        if query.table in check_supabase.COURSE_TABLES:  # read-only for students
            if action != "select":
                raise Refused()
            return [{"topic_id": "rain"}]
        if query.table == "usage" and action != "select":
            raise Refused()
        if query.table == "mock_attempts" and action == "update" and "started_at" in query.row:
            raise Refused()  # no column grant (0006_phase8.sql)
        if query.table == "conversations" and action == "update" and set(query.row) - {"title", "messages"}:
            raise Refused()  # no column grant (0009_chat_history.sql)
        if action == "delete":
            return [{"user_id": me, "id": 1}] if query.filters.get("user_id") == me else []
        if action == "select":
            return [{"user_id": me, "id": 1}]
        if action == "insert" and query.row.get("user_id", me) != me:
            raise Refused()
        if action == "update":
            if query.filters.get("user_id") != me:
                return []
            if query.row.get("username") and query.row["username"] != me.split("@")[0]:
                raise Refused()
        return [{"user_id": me, "id": 1}]


def factory(db):
    def make():
        client = types.SimpleNamespace(me=None)

        def sign_in(credentials):
            client.me = credentials["email"]
            return types.SimpleNamespace(user=types.SimpleNamespace(id=client.me))

        def otp(credentials):
            if isinstance(db, Strict):
                raise Refused()

        client.auth = types.SimpleNamespace(sign_in_with_password=sign_in,
                                            sign_in_with_otp=otp, sign_out=lambda: None)
        client.table = lambda name: Chain(db, client.me, name)
        client.rpc = lambda name, *params: Chain(db, client.me, name, "rpc")
        return client
    return make


class CheckTest(unittest.TestCase):
    def test_a_database_that_refuses_passes(self):
        checks = check_supabase.run_checks(factory(Strict()), USERS)
        self.assertEqual([c.name for c in checks if not c.passed], [])
        self.assertGreaterEqual(len(checks), 14)

    def test_a_wrong_test_login_is_a_plain_failure(self):
        make = factory(Strict())

        def wrong_password():
            client = make()

            def refuse(credentials):
                if credentials["email"] == USERS[1][0]:
                    raise Refused("Invalid login credentials")
                return types.SimpleNamespace(user=types.SimpleNamespace(id=credentials["email"]))
            client.auth.sign_in_with_password = refuse
            return client

        checks = check_supabase.run_checks(wrong_password, USERS)
        last = checks[-1]
        self.assertEqual((last.name, last.passed), ("test user 2 can log in", False))
        self.assertIn("Invalid login credentials", last.detail)
        self.assertIn("TEST_USER_2_PASSWORD", last.detail)
        self.assertTrue(all(c.passed for c in checks[:-1]))  # the visitor checks still ran

    def test_leaks_are_reported(self):
        checks = check_supabase.run_checks(factory(Leaky()), USERS)
        failed = {c.name for c in checks if not c.passed}
        for name in ("a visitor who is not logged in reads no reports",
                     "a visitor cannot count a question",
                     "a visitor cannot record an answer",
                     "sign-up with a non-IITK address is refused by the hook",
                     "student B reads only their own reports",
                     "student B cannot add a report as student A",
                     "students cannot change their question count directly",
                     "students cannot add a topic", "students cannot change topics",
                     "students cannot delete questions",
                     "student B reads only their own mock_attempts",
                     "student B cannot change student A's mock attempt",
                     "a student cannot move the start time of their own mock attempt",
                     "students cannot change mock_papers",
                     "test account B is not an admin",
                     "student B cannot make themselves an admin",
                     "a student cannot mark reports handled",
                     "a student cannot read the daily totals",
                     "a student cannot count the accounts",
                     "a visitor who is not logged in reads no alerts",
                     "a visitor cannot ask for an error alert",
                     "a student cannot read the alerts",
                     "a student's alert request with no errors gets no alert",
                     "a student cannot send a test alert",
                     "a visitor who is not logged in reads no conversations",
                     "student B reads only their own conversations",
                     "student B cannot change student A's chat",
                     "student B cannot delete student A's chat",
                     "student B cannot save a chat as student A",
                     "a student cannot give their chat to someone else"):
            self.assertIn(name, failed)


if __name__ == "__main__":
    unittest.main()
