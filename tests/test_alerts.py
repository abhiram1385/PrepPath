"""Error alerts (Phase 11) with a stand-in database and a stand-in mailer: no real
SMTP and no real Supabase. FakeAlertDb follows the same rules as error_alert() in
supabase/migrations/0011_alerts.sql, which the owner checks for real with
supabase/checks/0011_alerts_check.sql."""

import io
import re
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock
from zoneinfo import ZoneInfo

from preppath import alerts, config
from preppath.alerts import FAILED, NOT_DUE, OFF, SENT, Alert
from preppath.store import SupabaseStore
from scripts import alerts as alerts_script

IST = ZoneInfo(config.DAY_TIMEZONE)
START = datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc)  # 09:30 in India
TO = "owner@example.com"


class FakeAlertDb:
    """error_alert() and alert_result() with a clock the test moves."""

    def __init__(self):
        self.now, self.errors, self.alerts = START, [], []

    def log(self, kind, times=1):
        self.errors += [(kind, self.now)] * times

    def decide(self, kind):
        recent = sum(1 for k, t in self.errors
                     if k == kind and t > self.now - timedelta(minutes=config.ALERT_WINDOW_MINUTES))
        if recent < config.ALERT_ERROR_THRESHOLD:
            return None
        if any(a["kind"] == kind and a["at"] > self.now - timedelta(minutes=config.ALERT_COOLDOWN_MINUTES)
               for a in self.alerts):
            return None
        today = self.now.astimezone(IST).date()
        if sum(a["at"].astimezone(IST).date() == today for a in self.alerts) >= config.ALERT_MAX_PER_DAY:
            return None
        self.alerts.append({"kind": kind, "at": self.now, "status": "due"})
        return Alert(len(self.alerts), kind, recent, config.ALERT_WINDOW_MINUTES)

    def record(self, alert_id, sent):
        self.alerts[alert_id - 1]["status"] = "sent" if sent else "failed"


class FakeMailer:
    def __init__(self, fail=False):
        self.fail, self.sent = fail, []

    def send(self, to, subject, text):
        if self.fail:
            raise OSError("smtp down")
        self.sent.append((to, subject, text))


class AlertTestCase(unittest.TestCase):
    def setUp(self):
        self.db, self.mailer = FakeAlertDb(), FakeMailer()

    def error(self, kind="llm", times=1):
        """Logs errors the way the store does: each one may make an alert due."""
        outcomes = []
        for _ in range(times):
            self.db.log(kind)
            outcomes.append(alerts.after_error(kind, self.db.decide, self.db.record,
                                               make=lambda env: (self.mailer, TO), now=self.db.now))
        return outcomes


class AfterErrorTest(AlertTestCase):
    def test_the_fifth_error_in_the_window_sends_one_email_then_the_cooldown_holds(self):
        self.assertEqual(self.error(times=4), [NOT_DUE] * 4)
        self.assertEqual(self.error(), [SENT])
        self.assertEqual(len(self.mailer.sent), 1)
        to, subject, text = self.mailer.sent[0]
        self.assertEqual((to, subject), (TO, 'PrepPath alert: "llm" errors'))
        self.assertIn('5 "llm" errors in the last 15 minutes (06-12-2026, 09:30 IST).', text)
        self.assertEqual(self.db.alerts[0]["status"], "sent")
        self.db.now += timedelta(minutes=config.ALERT_COOLDOWN_MINUTES - 1)
        self.assertEqual(self.error(times=6), [NOT_DUE] * 6)  # cooldown
        self.assertEqual(len(self.mailer.sent), 1)
        self.db.now += timedelta(minutes=2)
        self.assertEqual(self.error(), [SENT])  # cooldown over, still 7 in the window
        self.assertEqual(len(self.mailer.sent), 2)

    def test_errors_spread_out_beyond_the_window_send_nothing(self):
        for _ in range(10):
            self.error()
            self.db.now += timedelta(minutes=4)  # at most 4 in any 15 minutes
        self.assertEqual(self.mailer.sent, [])

    def test_each_kind_has_its_own_cooldown_and_the_day_has_a_cap(self):
        kinds = [f"kind{n}" for n in range(config.ALERT_MAX_PER_DAY + 2)]
        outcomes = [self.error(kind, config.ALERT_ERROR_THRESHOLD)[-1] for kind in kinds]
        self.assertEqual(outcomes, [SENT] * config.ALERT_MAX_PER_DAY + [NOT_DUE] * 2)
        self.assertEqual(len(self.mailer.sent), config.ALERT_MAX_PER_DAY)
        self.db.now += timedelta(days=1)  # a new day in India
        self.assertEqual(self.error("kind7", config.ALERT_ERROR_THRESHOLD)[-1], SENT)

    def test_switched_off_nothing_is_asked_or_sent(self):
        decide = mock.Mock()
        with mock.patch.object(config, "ALERTS_ENABLED", False):
            outcome = alerts.after_error("llm", decide, mock.Mock(), make=lambda env: (self.mailer, TO))
        self.assertEqual(outcome, OFF)
        decide.assert_not_called()
        self.assertEqual(self.mailer.sent, [])

    def test_a_failing_mailer_raises_nothing_and_the_alert_is_marked_failed(self):
        self.mailer.fail = True
        with redirect_stderr(io.StringIO()) as log:
            self.assertEqual(self.error(times=5)[-1], FAILED)
        self.assertEqual(self.db.alerts[0]["status"], "failed")
        self.assertIn("could not send the alert email (OSError)", log.getvalue())
        self.assertNotIn("smtp down", log.getvalue())  # only the error's type

    def test_a_failing_database_raises_nothing(self):
        def broken(*args):
            raise ConnectionError("database down")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(alerts.after_error("llm", broken, broken), FAILED)
            alert = Alert(1, "llm", 5, 15)
            self.assertEqual(alerts.deliver(alert, broken, make=lambda env: (self.mailer, TO)), SENT)
        self.assertEqual(len(self.mailer.sent), 1)  # sent, though it could not be marked

    def test_without_the_settings_nothing_is_sent_and_the_alert_is_marked_failed(self):
        record = mock.Mock()
        with redirect_stderr(io.StringIO()) as log:
            self.assertEqual(alerts.deliver(Alert(3, "llm", 5, 15), record, env={}), FAILED)
        record.assert_called_once_with(3, False)
        self.assertIn("MissingSettingsError", log.getvalue())

    def test_laptop_mode_prints_and_never_opens_smtp(self):
        record = mock.Mock()
        with mock.patch("smtplib.SMTP_SSL", side_effect=AssertionError("no SMTP on the laptop")), \
                redirect_stdout(io.StringIO()) as out:
            outcome = alerts.deliver(Alert(4, "search", 6, 15), record, env={config.NO_LOGIN_SETTING: "1"},
                                     now=START)
        self.assertEqual(outcome, SENT)
        self.assertIn('[alert, not sent: laptop mode] PrepPath alert: "search" errors', out.getvalue())
        self.assertIn('6 "search" errors in the last 15 minutes', out.getvalue())

    def test_the_email_holds_only_kind_count_window_and_time(self):
        text = alerts.body(Alert(1, "llm", 7, 15), datetime(2026, 12, 6, 16, 10, tzinfo=timezone.utc))
        self.assertTrue(text.startswith('7 "llm" errors in the last 15 minutes (06-12-2026, 21:40 IST).'))
        self.assertNotRegex(text, r"@|user|question")
        test = alerts.body(Alert(2, config.ALERT_TEST_KIND, 0, 15), START)
        self.assertIn("A test alert from PrepPath", test)
        self.assertEqual(alerts.subject(Alert(2, config.ALERT_TEST_KIND, 0, 15)), "PrepPath alert: test")


class SmtpMailerTest(unittest.TestCase):
    def test_gmail_over_ssl_with_the_app_password(self):
        server = mock.MagicMock()
        with mock.patch("smtplib.SMTP_SSL") as smtp:
            smtp.return_value.__enter__.return_value = server
            alerts.SmtpMailer("sender@example.com", "app-password").send(TO, "Subject", "Text")
        args, kwargs = smtp.call_args
        self.assertEqual(args, ("smtp.gmail.com", 465))
        self.assertEqual(kwargs["timeout"], config.ALERT_SMTP_TIMEOUT_SECONDS)
        server.login.assert_called_once_with("sender@example.com", "app-password")
        message = server.send_message.call_args[0][0]
        self.assertEqual((message["From"], message["To"], message["Subject"]),
                         ("sender@example.com", TO, "Subject"))

    def test_the_settings_choose_the_mailer(self):
        env = {"ALERT_SMTP_USER": "sender@example.com", "ALERT_SMTP_PASSWORD": "pw", "ALERT_TO": TO}
        mailer, to = alerts.mailer_and_recipient(env)
        self.assertIsInstance(mailer, alerts.SmtpMailer)
        self.assertEqual(to, TO)
        self.assertIsInstance(alerts.mailer_and_recipient({**env, config.NO_LOGIN_SETTING: "1"})[0],
                              alerts.PrintMailer)
        with self.assertRaises(config.MissingSettingsError):
            alerts.mailer_and_recipient({"ALERT_SMTP_USER": "sender@example.com"})


class FakeClient:
    """Just enough of the Supabase client for log_error and the alert calls."""

    def __init__(self, insert_fails=False, due=None, rpc_fails=False):
        self.insert_fails, self.due, self.rpc_fails = insert_fails, due, rpc_fails
        self.inserted, self.calls = [], []

    def table(self, name):
        client = self

        class Query:
            def insert(self, row, **kwargs):
                if client.insert_fails:
                    raise ConnectionError("down")
                client.inserted.append((name, row))
                return self

            def execute(self):
                return types.SimpleNamespace(data=[])
        return Query()

    def rpc(self, name, params=None):
        self.calls.append((name, params))
        if self.rpc_fails:
            raise ConnectionError("down")
        data = self.due if name == "error_alert" else None
        return types.SimpleNamespace(execute=lambda: types.SimpleNamespace(data=data))


class StoreHookTest(unittest.TestCase):
    def setUp(self):
        self.mailer = FakeMailer()
        patcher = mock.patch.object(alerts, "mailer_and_recipient", lambda env=None: (self.mailer, TO))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_logged_error_that_makes_an_alert_due_sends_it_and_marks_it(self):
        client = FakeClient(due=[{"alert_id": 12, "error_count": 5, "window_minutes": 15}])
        SupabaseStore(client).log_error("llm", "What is the phi index? (a question must never reach the email)")
        self.assertEqual(client.inserted, [("errors", {"kind": "llm", "detail": mock.ANY})])
        self.assertEqual(client.calls, [("error_alert", {"kind": "llm"}),
                                        ("alert_result", {"alert_id": 12, "sent": True})])
        self.assertEqual(len(self.mailer.sent), 1)
        self.assertNotIn("phi index", self.mailer.sent[0][2])

    def test_not_due_sends_nothing(self):
        client = FakeClient(due=[])
        SupabaseStore(client).log_error("llm", "503")
        self.assertEqual(client.calls, [("error_alert", {"kind": "llm"})])
        self.assertEqual(self.mailer.sent, [])

    def test_when_everything_fails_the_page_goes_on_and_no_second_error_is_logged(self):
        self.mailer.fail = True
        client = FakeClient(due=[{"alert_id": 1, "error_count": 5, "window_minutes": 15}])
        with redirect_stderr(io.StringIO()):
            SupabaseStore(client).log_error("search", "Timeout")  # mail fails
            SupabaseStore(FakeClient(rpc_fails=True)).log_error("search", "Timeout")  # database fails
        self.assertEqual(len(client.inserted), 1)  # only the error itself

    def test_an_error_that_could_not_be_logged_asks_for_no_alert(self):
        client = FakeClient(insert_fails=True, due=[{"alert_id": 1, "error_count": 5, "window_minutes": 15}])
        SupabaseStore(client).log_error("search", "Timeout")
        self.assertEqual(client.calls, [])

    def test_the_alert_code_never_logs_an_error_itself(self):
        source = (config.ROOT / "preppath" / "alerts.py").read_text(encoding="utf-8")
        self.assertNotIn("log_error(", source)
        self.assertNotIn('"errors"', source)


class AlertMigrationTest(unittest.TestCase):
    def setUp(self):
        self.sql = (config.ROOT / "supabase" / "migrations" / "0011_alerts.sql").read_text(encoding="utf-8")

    def test_the_limits_in_the_database_are_the_ones_in_config(self):
        found = re.findall(r"(\d+)\)?;?\s*-- config\.(ALERT_[A-Z_]+)", self.sql)
        self.assertEqual({name for _, name in found},
                         {"ALERT_WINDOW_MINUTES", "ALERT_ERROR_THRESHOLD", "ALERT_COOLDOWN_MINUTES",
                          "ALERT_MAX_PER_DAY", "ALERT_RESULT_MINUTES"})
        for value, name in found:
            self.assertEqual(int(value), getattr(config, name), name)
        self.assertIn("values ('test', 0, alert_window)  -- config.ALERT_TEST_KIND", self.sql)
        self.assertEqual(config.ALERT_TEST_KIND, "test")
        self.assertIn("'Asia/Kolkata'", self.sql)
        self.assertEqual(config.DAY_TIMEZONE, "Asia/Kolkata")

    def test_access(self):
        self.assertIn("alter table public.alerts enable row level security;", self.sql)
        self.assertEqual(re.findall(r"grant [^;]*;", self.sql), [
            "grant select on public.alerts to authenticated;",
            "grant execute on function public.error_alert(text) to authenticated;",
            "grant execute on function public.alert_result(bigint, boolean) to authenticated;",
            "grant execute on function public.admin_test_alert() to authenticated;"])
        self.assertIn("using ((select public.is_admin()));", self.sql)
        self.assertNotRegex(self.sql, r"grant [^;]* on public\.errors")  # nobody gains the error log
        for function in ("error_alert(text)", "alert_result(bigint, boolean)", "admin_test_alert()"):
            self.assertIn(f"revoke execute on function public.{function} from public, anon;", self.sql)
        self.assertEqual(self.sql.count("set search_path = ''"), 3)
        self.assertEqual(self.sql.count("perform pg_advisory_xact_lock(hashtext('preppath.error_alert'));"), 2)
        self.assertNotRegex(self.sql, r"(?i)(drop table|delete from|truncate)")

    def test_the_owners_check_undoes_itself(self):
        check = (config.ROOT / "supabase" / "checks" / "0011_alerts_check.sql").read_text(encoding="utf-8")
        self.assertTrue(check.rstrip().endswith("end;\n$$;".strip()))
        self.assertIn("raise exception 'Alert check (undone, nothing kept)", check)
        self.assertNotRegex(check, r"(?i)\bcommit\b")


class ScriptTest(unittest.TestCase):
    SETTINGS = {"ALERT_SMTP_USER": "sender@example.com", "ALERT_SMTP_PASSWORD": "secret-app-password",
                "ALERT_TO": TO}

    def run_script(self, env, mailer_class):
        with mock.patch.object(config, "load_env", lambda: None), mock.patch.dict("os.environ", env, clear=True), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = alerts_script.main(["test"], mailer_class=mailer_class)
        return code, out.getvalue() + err.getvalue()

    def test_a_test_email_is_sent_without_showing_the_secrets(self):
        sent = []

        class Mailer:
            def __init__(self, user, password):
                pass

            def send(self, to, subject, text):
                sent.append((to, subject))
        code, output = self.run_script(self.SETTINGS, Mailer)
        self.assertEqual(code, 0)
        self.assertEqual(sent, [(TO, "PrepPath alert: test")])
        self.assertNotIn("secret-app-password", output)
        self.assertNotIn(TO, output)

    def test_a_refused_password_is_named_without_the_server_message(self):
        import smtplib

        class Mailer:
            def __init__(self, user, password):
                pass

            def send(self, to, subject, text):
                raise smtplib.SMTPAuthenticationError(535, b"secret-app-password rejected")
        code, output = self.run_script(self.SETTINGS, Mailer)
        self.assertEqual(code, 1)
        self.assertIn("Not sent (SMTPAuthenticationError). Gmail refused the user or the app password.", output)
        self.assertNotIn("secret-app-password", output)

    def test_missing_settings_stop_it(self):
        code, output = self.run_script({}, alerts.SmtpMailer)
        self.assertEqual(code, 1)
        self.assertIn("ALERT_SMTP_USER", output)


if __name__ == "__main__":
    unittest.main()
