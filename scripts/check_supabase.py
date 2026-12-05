"""Check the real Supabase project's protections with two test accounts (Phase 4).

    python -m scripts.check_supabase run

Needs in .env: SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, and two accounts made
through the app's sign-up: TEST_USER_1_EMAIL / TEST_USER_1_PASSWORD and
TEST_USER_2_EMAIL / TEST_USER_2_PASSWORD. One of them should not be a member of
the Supabase project team. These are test accounts: never put a real
student's password here.

Each check prints PASS or FAIL. It writes one report and one question count
for each test account, labelled as a check (and one saved chat, deleted again).
"""

import argparse
import os
import sys
import uuid
from dataclasses import dataclass

from preppath import config

TABLES = ("students", "usage", "reports", "errors", "topics", "questions", "lessons",
          "study_settings", "mastery", "attempts", "lesson_reads",  # Phase 7, own rows only
          "mock_papers", "mock_attempts",  # Phase 8
          "admins",  # Phase 9
          "conversations",  # saved Ask chats, 0009_chat_history.sql
          "alerts")  # error alerts, 0011_alerts.sql (admins only)
COURSE_TABLES = ("topics", "questions", "lessons", "mock_papers")  # read-only for students
HOOK_PROBE = "preppath-hook-check-{}@example.com"


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Supabase row-level security")
    parser.add_argument("command", choices=("run",))
    parser.parse_args(argv)
    config.load_env()
    try:
        settings = config.require_settings("database")
        users = [(os.environ[f"TEST_USER_{n}_EMAIL"], os.environ[f"TEST_USER_{n}_PASSWORD"])
                 for n in (1, 2)]
    except (config.MissingSettingsError, KeyError) as error:
        print(f"Stopped: missing setting {error}. See the script's description.", file=sys.stderr)
        return 1
    from supabase import create_client

    def client():
        return create_client(settings["SUPABASE_URL"], settings["SUPABASE_PUBLISHABLE_KEY"])

    checks = run_checks(client, users)
    for check in checks:
        print(f"{'PASS' if check.passed else 'FAIL'}  {check.name}"
              + (f": {check.detail}" if check.detail else ""))
    failed = sum(not c.passed for c in checks)
    print(f"\n{len(checks) - failed} passed, {failed} failed.")
    return 1 if failed else 0


ALERT_PROBE = "check_no_errors"  # a kind nothing logs, so no alert can be due

ANSWER_TIMES = {"search_ms": 1, "answer_ms": 1, "model_calls": 0}  # a check answer: no model call


def run_checks(make_client, users) -> list[Check]:
    checks = []
    visitor = make_client()
    for table in TABLES:
        rows, error = _select(visitor, table)
        checks.append(Check(f"a visitor who is not logged in reads no {table}",
                            not rows, error or f"{len(rows)} rows"))
    checks.append(_fails("a visitor cannot count a question",
                         lambda: visitor.rpc("use_message").execute()))
    checks.append(_fails("a visitor cannot record an answer",
                         lambda: visitor.rpc("record_answer", ANSWER_TIMES).execute()))
    checks.append(_fails("a visitor cannot ask for an error alert",
                         lambda: visitor.rpc("error_alert", {"kind": ALERT_PROBE}).execute()))

    probe = HOOK_PROBE.format(uuid.uuid4().hex[:8])
    checks.append(_fails(
        "sign-up with a non-IITK address is refused by the hook",
        lambda: visitor.auth.sign_in_with_otp({"email": probe,
                                               "options": {"should_create_user": True}}),
        f"if this fails, delete the account {probe} in Supabase and enable the hook"))

    (email_a, password_a), (email_b, password_b) = users
    a, b = make_client(), make_client()
    signed_in = []
    for number, (client, email, password) in enumerate(((a, email_a, password_a), (b, email_b, password_b)), 1):
        try:
            signed_in.append(client.auth.sign_in_with_password({"email": email, "password": password}).user)
        except Exception as error:  # a wrong .env value, not a protection problem
            checks.append(Check(
                f"test user {number} can log in", False,
                f"{getattr(error, 'message', None) or error}. Check TEST_USER_{number}_EMAIL and "
                f"TEST_USER_{number}_PASSWORD in .env: the full address and the exact password, "
                "with no quotes or < >. The student checks were not run."))
            return checks
    user_a, user_b = signed_in
    name_a, name_b = email_a.split("@")[0], email_b.split("@")[0]

    a.table("students").upsert({"username": name_a}, on_conflict="user_id").execute()
    b.table("students").upsert({"username": name_b}, on_conflict="user_id").execute()
    usage = a.rpc("use_message").execute().data[0]
    checks.append(Check("a student can count a question", bool(usage["allowed"]),
                        f"{usage['used']} of {usage['cap']} today"))
    try:  # Phase 9 monitoring: adds to student A's own row for today only
        a.rpc("record_answer", ANSWER_TIMES).execute()
        checks.append(Check("a student can record an answer's times", True))
    except Exception as error:
        checks.append(Check("a student can record an answer's times", False,
                            f"{type(error).__name__}: run 0008_phase9_monitoring.sql"))
    a.table("reports").insert({"course_code": "CHECK", "question": "security check",
                               "reply": "security check"}).execute()

    for table in ("students", "usage", "reports"):
        rows, error = _select(b, table)
        others = [r for r in rows if r.get("user_id") != user_b.id]
        checks.append(Check(f"student B reads only their own {table}", not others and not error,
                            error or f"{len(others)} rows of others"))
    rows, error = _select(b, "errors")
    checks.append(Check("students cannot read the error log", not rows,
                        error or f"{len(rows)} rows"))

    checks.append(_fails("student B cannot add a report as student A",
                         lambda: b.table("reports").insert({
                             "user_id": user_a.id, "course_code": "CHECK",
                             "question": "x", "reply": "x"}).execute()))
    checks.append(_fails("student B cannot take student A's username",
                         lambda: b.table("students").update({"username": name_a})
                         .eq("user_id", user_b.id).execute()))
    changed = (b.table("students").update({"username": name_b})
               .eq("user_id", user_a.id).execute().data)
    checks.append(Check("student B cannot change student A's row", not changed,
                        f"{len(changed or [])} rows changed"))
    checks.append(_fails("students cannot change their question count directly",
                         lambda: b.table("usage").update({"messages": 0})
                         .eq("user_id", user_b.id).execute()))
    for table in COURSE_TABLES:
        rows, error = _select(b, table)
        checks.append(Check(f"a student can read {table}", not error,
                            error or f"{len(rows)} rows (0 until published from the laptop)"))
    checks.append(_fails("students cannot add a topic",
                         lambda: b.table("topics").insert({
                             "course_code": "CHECK", "topic_id": "check", "name": "x", "unit": "x",
                             "study_order": 1, "pyq_weight": 0, "pyq_raw_share": 0, "pyq_marks": 0,
                             "pyq_questions": 0, "pyq_papers": 0, "pyq_papers_total": 0,
                             "coverage": "missing"}).execute()))
    for table in COURSE_TABLES:
        checks.append(_fails(f"students cannot change {table}",
                             lambda table=table: b.table(table).update({"course_code": "CHECK"})
                             .neq("course_code", "").execute()))
        checks.append(_fails(f"students cannot delete {table}",
                             lambda table=table: b.table(table).delete()
                             .neq("course_code", "").execute()))

    # Phase 8: a mock attempt is the student's own, and its start time is the database's
    attempt = a.table("mock_attempts").insert({"course_code": "CHECK", "paper_id": "check"}).execute().data[0]
    rows, error = _select(b, "mock_attempts")
    others = [r for r in rows if r.get("user_id") != user_b.id]
    checks.append(Check("student B reads only their own mock_attempts", not others and not error,
                        error or f"{len(others)} rows of others"))
    changed = b.table("mock_attempts").update({"score": 99}).eq("id", attempt["id"]).execute().data
    checks.append(Check("student B cannot change student A's mock attempt", not changed,
                        f"{len(changed or [])} rows changed"))
    checks.append(_fails("a student cannot move the start time of their own mock attempt",
                         lambda: a.table("mock_attempts").update({"started_at": "2000-01-01T00:00:00+00:00"})
                         .eq("id", attempt["id"]).execute()))

    # Saved Ask chats (0009_chat_history.sql): each student's own, to read, change and delete
    try:
        chat = a.table("conversations").insert({"course_code": "CHECK", "title": "security check",
                                                "messages": []}).execute().data[0]
    except Exception as error:
        checks.append(Check("a student can save a chat", False,
                            f"{type(error).__name__}: run 0009_chat_history.sql"))
    else:
        checks.append(Check("a student can save a chat", True))
        rows, error = _select(b, "conversations")
        others = [r for r in rows if r.get("user_id") != user_b.id]
        checks.append(Check("student B reads only their own conversations", not others and not error,
                            error or f"{len(others)} rows of others"))
        changed = b.table("conversations").update({"title": "x"}).eq("id", chat["id"]).execute().data
        checks.append(Check("student B cannot change student A's chat", not changed,
                            f"{len(changed or [])} rows changed"))
        deleted = b.table("conversations").delete().eq("id", chat["id"]).execute().data
        checks.append(Check("student B cannot delete student A's chat", not deleted,
                            f"{len(deleted or [])} rows deleted"))
        checks.append(_fails("student B cannot save a chat as student A",
                             lambda: b.table("conversations").insert({
                                 "user_id": user_a.id, "course_code": "CHECK", "title": "x",
                                 "messages": []}).execute()))
        checks.append(_fails("a student cannot give their chat to someone else",
                             lambda: a.table("conversations").update({"user_id": user_b.id})
                             .eq("id", chat["id"]).execute()))
        a.table("conversations").delete().eq("id", chat["id"]).execute()  # the check's own chat

    # Phase 9: admin rights come only from the admins table, which no student can write
    for name, session in (("A", a), ("B", b)):
        admin = session.rpc("is_admin").execute().data
        checks.append(Check(f"test account {name} is not an admin", admin is False,
                            "" if admin is False else "use test accounts that are not in public.admins"))
    checks.append(_fails("student B cannot make themselves an admin",
                         lambda: b.table("admins").insert({"user_id": user_b.id}).execute()))
    changed = (b.table("reports").update({"handled_note": "check"})
               .eq("course_code", "CHECK").execute().data)
    checks.append(Check("a student cannot mark reports handled", not changed,
                        f"{len(changed or [])} rows changed"))
    checks.append(_fails("a student cannot read the daily totals",
                         lambda: b.rpc("admin_usage", {"days": 14}).execute()))
    checks.append(_fails("a student cannot count the accounts",
                         lambda: b.rpc("admin_students").execute()))
    # Phase 11: alerts are read by admins only, and the database decides when one is due
    rows, error = _select(b, "alerts")
    checks.append(Check("a student cannot read the alerts", not rows, error or f"{len(rows)} rows"))
    try:
        due = b.rpc("error_alert", {"kind": ALERT_PROBE}).execute().data
        checks.append(Check("a student's alert request with no errors gets no alert", not due,
                            f"{len(due or [])} alerts"))
    except Exception as error:
        checks.append(Check("a student's alert request with no errors gets no alert", False,
                            f"refused ({type(error).__name__}): is 0011_alerts.sql run?"))
    checks.append(_fails("a student cannot send a test alert",
                         lambda: b.rpc("admin_test_alert").execute()))
    for session in (a, b):
        session.auth.sign_out()
    return checks


def _select(client, table):
    try:
        return client.table(table).select("*").execute().data or [], ""
    except Exception as error:  # refused outright: also a pass for these checks
        return [], f"refused ({type(error).__name__})"


def _fails(name, call, hint="") -> Check:
    try:
        call()
    except Exception as error:
        return Check(name, True, f"refused ({type(error).__name__})")
    return Check(name, False, hint or "it was allowed")


if __name__ == "__main__":
    sys.exit(main())
