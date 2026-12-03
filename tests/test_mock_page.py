"""The mock paper screen (Phase 8, inside Practice), in laptop mode with the laptop
store and logged in with the fake Supabase store, on an invented paper."""

from datetime import datetime, timedelta, timezone

from app import mock_page
from app.study import PRACTICE
from preppath import config
from preppath.lessons.publish import PublishedLessons
from preppath.mock.publish import PublishedMocks
from preppath.practice.laptop import LaptopStore
from preppath.practice.publish import PublishedQuestions
from preppath.topics.publish import PublishedCopy
from tests.test_app import EMAIL, PASSWORD, AppTestCase, LoginTestCase
from tests.test_study_pages import PRACTICE_ROWS
from tests.test_topics_page import LESSONS, QUESTIONS, TOPICS

SOURCE = [{"file_name": "L1.pdf", "page": 3, "drive_id": "abc_1"}]


def question(qid, section, kind, marks, topic, text, **more):
    return {"question_id": qid, "section": section, "kind": kind, "marks": marks, "negative": False,
            "multiple": False, "topic_id": topic, "text": text, "options": [], "correct": [], "parts": [],
            "model_answer": "", "marking_points": [], "hint": "A hint.", "solution": "Worked solution.",
            "sources": SOURCE, **more}


PAPER = {
    "course_code": "XY101", "paper_id": "XY101-endsem-1", "exam_type": "endsem", "title": "Mock endsem 1",
    "marks": 9.0, "minutes": 90,
    "sections": [{"name": "Part I", "marks": 3.5, "minutes": 30, "negative": True, "multiple": False,
                  "template": "endsem 2025 Part I"},
                 {"name": "Part II", "marks": 5.5, "minutes": 60, "negative": False, "multiple": False,
                  "template": "endsem 2023 Part II"}],
    "based_on": ["endsem 2025 Part I", "endsem 2023 Part II"],
    "warning": "This mock follows only 2 past endsem papers, so its marks split may differ from your exam.",
    "questions": [
        question("tf1", "Part I", "truefalse", 0.5, "rain", "Rain is measured in mm.", negative=True,
                 options=["TRUE", "FALSE"], correct=[0]),
        question("op1", "Part I", "options", 3, "floods", "Floods follow?", options=["Rain", "Drought", "Wind"],
                 correct=[0]),
        question("nu1", "Part II", "numerical", 4, "floods", "A catchment of 2 km2 gets 10 mm.",
                 parts=[{"text": "Volume in m3", "answer": 20000, "unit": "m3", "marks": 2},
                        {"text": "Runoff ratio", "answer": 1, "unit": "", "marks": 2}]),
        question("th1", "Part II", "theory", 1.5, "rain", "Explain why gauges differ.",
                 model_answer="Wind and splash.", marking_points=["wind", "splash"]),
    ],
}
START = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


class MockPageChecks:
    def study_store(self):
        raise NotImplementedError

    def at(self, moment):
        self.patch(mock_page, "now", lambda: moment)

    def mock_mode(self):
        app = self.started(PRACTICE)
        app.radio(key="practice_mode").set_value("A mock paper").run()
        self.ok(app)
        return app

    def begin(self):
        """Started at START (the store's clock), and the page clock at START."""
        self.at(START)
        app = self.mock_mode()
        app.checkbox(key="sure_XY101-endsem-1").check().run()
        self.click(app, "Start the paper")
        return app

    def attempt(self):
        return self.study_store().mock_attempts("XY101")[-1]

    def test_paper_choice_shows_time_rules_and_warning(self):
        app = self.mock_mode()
        text = self.markdown(app)
        self.assertIn("**Mock endsem 1** · 9 marks · 1 h 30 min", text)
        captions = " ".join(c.value for c in app.caption)
        self.assertIn("Part I: 3.5 marks, 30 min, then the next part starts", captions)
        self.assertIn("TRUE/FALSE has negative marking", captions)
        self.assertIn("Follows: endsem 2025 Part I; endsem 2023 Part II", captions)
        self.assertIn("only 2 past endsem papers", app.warning[0].value)
        start = next(b for b in app.button if b.label == "Start the paper")
        self.assertTrue(start.disabled)

    def test_write_part_by_part_then_marked_with_mastery(self):
        app = self.begin()
        self.assertEqual(app.subheader[0].value, "Mock endsem 1")
        self.assertIn("Time left for Part I: **0:30:00**", app.info[0].value)
        app.radio(key=f"mock_{self.attempt()['id']}_tf1").set_value("FALSE").run()
        self.ok(app)
        self.assertEqual(self.attempt()["answers"], {"tf1": 1})  # saved as the student goes
        self.at(START + timedelta(minutes=10))
        app.checkbox(key=f"end_{self.attempt()['id']}_0").check().run()
        self.click(app, "Finish Part I and start Part II")
        self.assertIn("Time left for Part II: **1:00:00**", app.info[0].value)
        attempt_id = self.attempt()["id"]
        self.assertIn("answer in m3", app.text_input(key=f"mock_{attempt_id}_nu1_1").label)
        self.assertIn("a number without a unit", app.text_input(key=f"mock_{attempt_id}_nu1_2").label)
        app.text_input(key=f"mock_{attempt_id}_nu1_1").input("20000").run()
        app.text_input(key=f"mock_{attempt_id}_nu1_2").input("3").run()
        app.text_area(key=f"mock_{attempt_id}_th1").input("Wind blows rain past the gauge.").run()
        self.assertEqual(self.attempt()["answers"], {"tf1": 1, "nu1": [20000.0, 3.0]})  # written answers stay here
        app.checkbox(key=f"end_{attempt_id}_1").check().run()
        self.click(app, "Hand in the paper")
        self.assertIn("**Your answer:** Wind blows rain past the gauge.", self.markdown(app))
        see = next(b for b in app.button if b.label == "See my results")
        self.assertTrue(see.disabled)  # the written answer must be self-marked first
        app.radio(key=f"self_mock_{attempt_id}_th1").set_value("Partly").run()
        self.click(app, "See my results")
        attempt = self.attempt()
        # TRUE/FALSE wrong: -0.5 (negative marking); objective unanswered: 0; part 1 right: 2; theory partly: 0.75
        self.assertEqual(attempt["marks"], {"tf1": -0.5, "op1": 0.0, "nu1": 2.0, "th1": 0.75})
        self.assertEqual((attempt["score"], attempt["max_score"]), (2.25, 9.0))
        self.assertTrue(attempt["submitted_at"])
        self.assertEqual(app.subheader[0].value, "Mock endsem 1: 2.25 of 9 marks")
        self.assertIn("Negative marking took away 0.5 marks.", " ".join(c.value for c in app.caption))
        # rain: (-0.5 + 0.75) / 2 = 0.125; floods: 2 / 7
        mastery = self.study_store().mastery("XY101")
        self.assertAlmostEqual(mastery["rain"], round(0.3 * 0.125, 4))
        self.assertAlmostEqual(mastery["floods"], round(0.3 * 2 / 7, 4))
        self.assertIn("**Right answer:** 20000 m3; 1", self.markdown(app))
        self.click(app, "Back to the mock papers")
        self.assertTrue(any(b.label.startswith("See results of") and b.label.endswith("2.25 of 9")
                            for b in app.button))

    def test_time_up_marks_the_saved_answers(self):
        app = self.begin()
        attempt_id = self.attempt()["id"]
        app.radio(key=f"mock_{attempt_id}_tf1").set_value("TRUE").run()
        self.at(START + timedelta(minutes=95))  # past both parts and the grace time
        app.run()
        self.ok(app)
        self.assertIn("Time is up or you handed the paper in.", app.success[0].value)
        self.assertNotIn("Time left", " ".join(i.value for i in app.info))
        app.radio(key=f"self_mock_{attempt_id}_th1").set_value("Not yet").run()
        self.click(app, "See my results")
        self.assertEqual(self.attempt()["marks"]["tf1"], 0.5)

    def test_late_answers_are_not_saved(self):
        app = self.begin()
        attempt_id = self.attempt()["id"]
        self.at(START + timedelta(minutes=29, seconds=59))
        app.run()  # Part I still runs on this page
        self.at(START + timedelta(minutes=32))  # the page was left open past Part I's time and grace
        app.radio(key=f"mock_{attempt_id}_tf1").set_value("TRUE").run()
        self.ok(app)
        self.assertEqual(self.attempt()["answers"], {})

    def test_a_new_session_shows_the_saved_answers(self):
        app = self.begin()
        attempt_id = self.attempt()["id"]
        app.radio(key=f"mock_{attempt_id}_op1").set_value("Drought").run()
        again = self.mock_mode()  # a refresh: a new session on the same attempt
        self.assertEqual(again.radio(key=f"mock_{attempt_id}_op1").value, "Drought")
        self.assertIn("Time left for Part I: **0:30:00**", again.info[0].value)  # the clock did not restart


class LaptopMockTest(AppTestCase, MockPageChecks):
    def setUp(self):
        super().setUp()
        PublishedCopy(config.TOPICS_DIR).save("XY101", TOPICS, QUESTIONS)
        PublishedLessons(config.LESSONS_DIR).save("XY101", LESSONS)
        PublishedQuestions(config.PRACTICE_DIR).save("XY101", PRACTICE_ROWS)
        PublishedMocks(config.MOCK_DIR).save("XY101", [PAPER])
        self.patch(LaptopStore, "start_mock", self.start_at(LaptopStore.start_mock))

    def start_at(self, original):
        def start_mock(store, course_code, paper_id):  # the laptop store uses the real clock
            row = original(store, course_code, paper_id)
            store.save_mock(row["id"])
            data = store._read()
            data["mocks"][-1]["started_at"] = START.isoformat()
            store._write(data)
            return {**row, "started_at": START.isoformat()}
        return start_mock

    def study_store(self):
        return LaptopStore(config.TOPICS_DIR, config.LESSONS_DIR, config.PRACTICE_DIR, config.LAPTOP_STUDY_FILE,
                           config.MOCK_DIR)

    def started(self, page):
        return self.start(page)

    def test_no_mock_paper_yet(self):
        config.MOCK_DIR.joinpath("XY101_published.json").unlink()
        app = self.mock_mode()
        self.assertEqual(app.info[0].value, "No mock paper for this course yet.")


class LoggedInMockTest(LoginTestCase, MockPageChecks):
    def study_store(self):
        return self.store

    def setUp(self):
        super().setUp()
        self.accounts.passwords[EMAIL] = PASSWORD
        self.store.topic_rows, self.store.question_rows = TOPICS, PRACTICE_ROWS
        self.store.lesson_rows, self.store.mock_rows = LESSONS, [PAPER]
        self.store.now = START

    def started(self, page):
        app = self.start(page)
        self.log_in(app)
        return app

    def mock_mode(self):
        if not hasattr(self, "_app"):
            self._app = super().mock_mode()
            return self._app
        # a refresh: a new session, logged in again, on the same store
        app = self.start(PRACTICE)
        self.log_in(app)
        app.radio(key="practice_mode").set_value("A mock paper").run()
        self.ok(app)
        return app

    def test_database_failure_is_shown(self):
        app = self.mock_mode()
        self.store.fail = True
        self.store.mock_papers = lambda course: (_ for _ in ()).throw(
            mock_page.StoreError("The PrepPath database could not be reached. Try again in a minute."))
        app.run()
        self.assertIn("could not be reached", app.error[0].value)
