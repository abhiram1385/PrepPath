"""The Admin page (Phase 9) in the app, with stand-ins for Supabase. Usernames are invented."""

import io
import unittest
from contextlib import redirect_stderr
from unittest import mock

from app import admin_page
from app.study import ADMIN, PAGE_LABELS, PAGES, PLAN
from preppath import config
from preppath.store import StoreError
from tests.auth.fakes import FakeStore
from tests.test_app import EMAIL, PASSWORD, LoginTestCase

TOPICS = [{"course_code": "XY101", "topic_id": "rain", "name": "Rain"},
          {"course_code": "XY101", "topic_id": "floods", "name": "Floods"}]


class AdminPageTest(LoginTestCase):
    def setUp(self):
        super().setUp()
        self.accounts.passwords[EMAIL] = PASSWORD
        self.store.question_rows = [{"course_code": "XY101", "question_id": "q1", "source": "pyq"},
                                    {"course_code": "XY101", "question_id": "g1", "source": "generated"},
                                    {"course_code": "XY101", "question_id": "g2", "source": "generated"}]
        self.store.lesson_rows = [{"course_code": "XY101", "topic_id": "rain"}]
        self.store.mock_rows = [{"course_code": "XY101", "paper_id": "XY101-midsem-1"}]
        self.store.save_report("XY101", "What is runoff?", "Runoff is [1].", "notes.pdf, page 2", "Wrong page")
        self.store.save_report("XY101", "What is the phi index?", "Not in the material.", "", "")
        self.store.error_rows = [{"created_at": "2026-12-03T10:00:00+00:00", "kind": "search", "detail": "ConnectionError"},
                                 {"created_at": "2026-12-03T09:00:00+00:00", "kind": "search", "detail": "Timeout"},
                                 {"created_at": "2026-12-03T08:00:00+00:00", "kind": "llm", "detail": "503"}]
        self.store.usage_rows = [
            {"day": "2026-12-03", "students": 2, "messages": 9, "answers": 8, "model_calls": 10,
             "avg_search_ms": 400, "avg_answer_ms": 2000},
            {"day": "2026-12-02", "students": 1, "messages": 4, "answers": 4, "model_calls": 4,
             "avg_search_ms": 1000, "avg_answer_ms": 5000},
            {"day": "2026-12-01", "students": 1, "messages": 2, "answers": 0, "model_calls": 0,
             "avg_search_ms": None, "avg_answer_ms": None}]  # before 0008: questions counted, no times
        self.store.student_count = 5

    def opened(self, admin):
        self.store.admin = admin
        self.store.topic_rows = []  # Today's plan opens first; the admin page reads the topics later
        app = self.start(page=None)
        self.log_in(app)
        self.store.topic_rows = TOPICS
        return app

    def test_students_see_no_admin_page(self):
        app = self.opened(admin=False)
        self.assertEqual(app.radio(key="page").options, [PAGE_LABELS[p] for p in PAGES])
        self.assertEqual(app.radio(key="page").value, PLAN)
        self.assertNotIn("Admin", [h.value for h in app.header])
        # the page is only convenience: the database refuses these reads (DatabaseRefusalTest, 0007)

    def test_reports_are_read_and_handled(self):
        app = self.opened(admin=True)
        self.assertEqual(app.radio(key="page").options, [PAGE_LABELS[p] for p in (*PAGES, ADMIN)])
        app.radio(key="page").set_value(ADMIN).run()
        self.ok(app)
        self.assertIn("**2 open**, 0 handled.", self.markdown(app))
        reports = [e for e in app.expander if "XY101" in e.label]
        self.assertEqual(len(reports), 2)
        self.assertIn("What is the phi index?", reports[0].label)  # newest first
        self.assertIn("**Student's note:** Wrong page", self.markdown(app))
        app.text_input(key="handle_note_1").input("Fixed the citation")
        next(b for b in app.button if b.label == "Mark handled" and "handle_1" in str(b.form_id)).click().run()
        self.ok(app)
        self.assertEqual(self.store.handled[1][1], "Fixed the citation")
        self.assertIn("**1 open**, 1 handled.", self.markdown(app))
        app.radio(key="admin_reports_show").set_value("Handled").run()
        self.assertIn("Fixed the citation", app.success[0].value)

    def test_monitoring_and_published_content(self):
        app = self.opened(admin=True)
        app.radio(key="page").set_value(ADMIN).run()
        app.radio(key="admin_section").set_value(admin_page.MONITORING).run()
        self.ok(app)
        # averages weighted by answers: (8 x 0.4 + 4 x 1.0) / 12 = 0.6 s; (8 x 2 + 4 x 5) / 12 = 3.0 s
        self.assertEqual([m.value for m in app.metric], ["5", "15", "3", "14", "0.6 s", "3.0 s"])
        days = app.table[0].value
        self.assertEqual(list(days["Model calls"]), [10, 4, 0])
        self.assertEqual(list(days["Search"]), ["0.4 s", "1.0 s", "—"])
        kinds = app.table[1].value
        self.assertEqual(list(kinds["Kind"]), ["search", "llm"])
        self.assertEqual(list(kinds["Count"]), [2, 1])
        app.radio(key="admin_section").set_value(admin_page.CONTENT).run()
        self.ok(app)
        row = app.table[0].value.iloc[0]
        self.assertEqual((row["Course"], row["Topics"], row["Lessons"], row["Past-paper questions"],
                          row["Generated questions"], row["Mock papers"]), ("XY101", 2, 1, 1, 2, 1))

    def monitoring(self):
        app = self.opened(admin=True)
        app.radio(key="page").set_value(ADMIN).run()
        app.radio(key="admin_section").set_value(admin_page.MONITORING).run()
        self.ok(app)
        return app

    def test_alerts_are_listed_newest_first(self):
        self.store.alert_rows = [
            {"created_at": "2026-12-06T16:10:00+00:00", "kind": "test", "error_count": 0,
             "window_minutes": 15, "status": "sent"},
            {"created_at": "2026-12-06T10:35:00+00:00", "kind": "llm", "error_count": 7,
             "window_minutes": 15, "status": "failed"}]
        app = self.monitoring()
        self.assertIn("Alerts", [h.value for h in app.subheader])
        table = app.table[-1].value
        self.assertEqual(list(table["When"]), ["6 Dec 2026, 21:40", "6 Dec 2026, 16:05"])
        self.assertEqual(list(table["Errors"]), ["—", "7 in 15 min"])
        self.assertEqual(list(table["Email"]), ["emailed", "email failed"])

    def test_no_errors_still_shows_the_alerts(self):
        self.store.error_rows = []
        app = self.monitoring()
        self.assertIn("No alerts yet.", [c.value for c in app.caption])
        self.assertIn("Alerts", [h.value for h in app.subheader])

    def test_a_test_alert_is_emailed_and_marked(self):
        from preppath import alerts

        sent = []
        mailer = type("Mailer", (), {"send": lambda self, to, subject, text: sent.append(subject)})()
        with mock.patch.object(alerts, "mailer_and_recipient", lambda env=None: (mailer, "owner@example.com")):
            app = self.monitoring()
            self.click(app, "Send a test alert")
        self.ok(app)
        self.assertEqual(sent, ["PrepPath alert: test"])
        self.assertEqual(self.store.alert_results, [(99, True)])
        self.assertIn("Test alert emailed", app.success[0].value)

    def test_a_test_alert_that_cannot_be_sent_says_which_secrets_to_check(self):
        from preppath import alerts

        with mock.patch.object(alerts, "mailer_and_recipient", side_effect=config.MissingSettingsError("x")),                 redirect_stderr(io.StringIO()):
            app = self.monitoring()
            self.click(app, "Send a test alert")
        self.assertIn("ALERT_SMTP_PASSWORD", app.error[0].value)
        self.assertEqual(self.store.alert_results, [(99, False)])

    def test_no_test_alert_when_todays_alerts_are_used_up_or_alerts_are_off(self):
        self.store.test_alerts_left = 0
        app = self.monitoring()
        self.click(app, "Send a test alert")
        self.assertIn("used up", app.warning[0].value)
        with mock.patch.object(config, "ALERTS_ENABLED", False):
            self.click(app, "Send a test alert")
        self.assertIn("switched off", app.warning[0].value)

    def test_logging_out_forgets_the_admin_check(self):
        app = self.opened(admin=True)
        self.click(app, "Log out")
        self.store.admin = False
        self.store.topic_rows = []
        self.log_in(app)
        self.assertEqual(app.radio(key="page").options, [PAGE_LABELS[p] for p in PAGES])

    def test_a_failed_admin_check_means_no_admin_page(self):
        self.store.fail = True
        app = self.opened(admin=True)
        self.assertNotIn(PAGE_LABELS[ADMIN], app.radio(key="page").options)


class LocalTimeTest(unittest.TestCase):
    def test_india_time(self):
        self.assertEqual(admin_page.local("2026-12-03T10:35:00+00:00"), "3 Dec 2026, 16:05")
        self.assertEqual(admin_page.local("2026-12-03T10:35:00Z"), "3 Dec 2026, 16:05")


class DatabaseRefusalTest(unittest.TestCase):
    def test_the_fake_store_refuses_non_admins_like_the_database(self):
        store = FakeStore()
        for call in (lambda: store.handle_report(1, "x"), store.admin_errors, store.admin_usage, store.admin_students,
                     store.admin_alerts, store.admin_test_alert):
            with self.assertRaises(StoreError):
                call()


if __name__ == "__main__":
    unittest.main()
