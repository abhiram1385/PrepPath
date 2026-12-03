"""The whole student flow in one session (Phase 9): sign-up, setup, diagnostic,
plan, lesson, Ask, practice with a trace, mastery updates, the revised plan, a
mock paper and its results. Run logged in with the stand-ins for Supabase and in
laptop mode with the laptop store, on the invented course of the page tests.

The page tests check each screen in detail; this test checks that the screens
work one after another for the same student and that each step changes what the
next one shows."""

import re
from datetime import timedelta
from unittest import mock

from app import mock_page, study
from app.study import ASK, LEARN, PLAN, PRACTICE
from preppath import config
from preppath.lessons.publish import PublishedLessons
from preppath.mock.publish import PublishedMocks
from preppath.practice.laptop import LaptopStore
from preppath.practice.publish import PublishedQuestions
from preppath.topics.publish import PublishedCopy
from tests.auth.fakes import CODE
from tests.chat.fakes import FakeLLM
from tests.test_app import EMAIL, PASSWORD, AppTestCase, LoginTestCase
from tests import test_mock_page
from tests.test_mock_page import PAPER, START
from tests.test_study_pages import PRACTICE_ROWS
from tests.test_topics_page import LESSONS, QUESTIONS, TOPICS


def minutes(plan_text: str, topic: str) -> int:
    """The minutes today's plan gives a topic (0 when it is not in today's plan)."""
    found = re.search(rf"\*\*(?:Learn|Practise):\*\* {topic} · (\d+) min", plan_text)
    return int(found.group(1)) if found else 0


class StudentFlow:
    """The flow; a subclass says how the student gets in and where the study data is."""

    def study_store(self):
        raise NotImplementedError

    def enter(self):
        """The app on Today's plan with the student in."""
        raise NotImplementedError

    def button(self, app, key):
        app.button(key=key).click().run()
        self.ok(app)

    def go(self, app, page):
        app.sidebar.radio(key="page").set_value(page).run()
        self.ok(app)
        self.assertEqual(app.title[0].value, "PrepPath" if page == ASK else page)

    def test_the_whole_flow(self):
        self.llm = FakeLLM("The phi index is a rainfall rate [1].")
        thresholds = mock.patch.dict(config.REFUSAL_THRESHOLDS, {"hybrid+rerank": 0.0})
        thresholds.start()
        self.addCleanup(thresholds.stop)
        self.patch(mock_page, "now", lambda: START)
        store = self.study_store()

        # 1. In, on Today's plan: exam date and hours first
        app = self.enter()
        self.assertEqual(app.title[0].value, "Today's plan")
        app.date_input[0].set_value(study.today() + timedelta(days=10))
        app.number_input[0].set_value(3.0)
        self.click(app, "Save")

        # 2. The diagnostic: Rain known, Floods not studied yet
        self.assertEqual(app.subheader[0].value, "Diagnostic: about 10 minutes")
        app.radio(key="diag_rain-g1").set_value("mm")
        app.radio(key="diag_floods-g1").set_value("Not studied yet")
        self.click(app, "Finish the diagnostic")
        self.assertEqual(store.mastery("XY101"), {"rain": 1.0, "floods": 0.0, "wells": 0.0})

        # 3. The first plan: Rain needs only practice, Floods a lesson
        first_plan = self.markdown(app)
        first_readiness = app.metric[0].value
        self.assertEqual(first_readiness, "20%")
        self.assertIn("**Learn:** Floods", first_plan)
        rain_before = minutes(first_plan, "Rain")
        self.assertGreater(rain_before, 0)

        # 4. The plan's task opens the lesson; the student marks it studied
        self.button(app, "task_1")
        self.assertEqual(app.title[0].value, LEARN)
        self.assertIn(r"Floods \*damage\* towns. \[1\]", self.markdown(app))
        self.button(app, "read_floods")
        self.assertEqual(store.lessons_read("XY101"), {"floods"})

        # 5. Ask: a cited answer from the course material
        self.go(app, ASK)
        self.ask(app, "What is the phi index rainfall rate?")
        text = self.markdown(app)
        self.assertIn("The phi index is a rainfall rate \\[1\\].", text)
        self.assertIn("\\[1\\] infiltration.pdf, page 4", text)

        # 6. Practice: a wrong answer on Floods, and the trace finds the gap in Rain
        self.go(app, PRACTICE)
        app.selectbox(key="practice_topic").set_value("floods").run()
        app.text_input(key="answer_floods-g3").input("5").run()
        self.button(app, "check_floods-g3")
        app.radio(key="trace_rain-g1").set_value("kg").run()
        self.button(app, "trace_check_rain-g1")
        self.assertIn("The gap starts at **Rain**", app.success[0].value)
        self.assertEqual(store.study_settings("XY101")["focus_topic"], "rain")
        self.assertLess(store.mastery("XY101")["rain"], 1.0)  # the wrong trace answer lowered it

        # 7. A right answer on Floods raises its mastery
        app.radio(key="answer_floods-g1").set_value("Rain").run()
        self.button(app, "check_floods-g1")
        self.assertIn("Right.", app.success[0].value)
        floods_after_practice = store.mastery("XY101")["floods"]
        self.assertGreater(floods_after_practice, 0.0)

        # 8. The revised plan gives Rain more time now that it is no longer mastered
        self.go(app, PLAN)
        revised = self.markdown(app)
        self.assertGreater(minutes(revised, "Rain"), rain_before)
        self.assertLess(revised.index("Rain"), revised.index("Floods"))

        # 9. A mock paper, part by part, then self-marking and the results
        self.go(app, PRACTICE)
        app.radio(key="practice_mode").set_value("A mock paper").run()
        self.ok(app)
        app.checkbox(key="sure_XY101-endsem-1").check().run()
        self.click(app, "Start the paper")
        attempt = store.mock_attempts("XY101")[-1]["id"]
        app.radio(key=f"mock_{attempt}_tf1").set_value("TRUE").run()
        app.radio(key=f"mock_{attempt}_op1").set_value("Rain").run()
        app.checkbox(key=f"end_{attempt}_0").check().run()
        self.click(app, "Finish Part I and start Part II")
        app.text_input(key=f"mock_{attempt}_nu1_1").input("20000").run()
        app.text_input(key=f"mock_{attempt}_nu1_2").input("1").run()
        app.text_area(key=f"mock_{attempt}_th1").input("Wind and splash.").run()
        app.checkbox(key=f"end_{attempt}_1").check().run()
        self.click(app, "Hand in the paper")
        app.radio(key=f"self_mock_{attempt}_th1").set_value("Got it").run()
        self.click(app, "See my results")
        self.assertEqual(app.subheader[0].value, "Mock endsem 1: 9 of 9 marks")
        result = store.mock_attempts("XY101")[-1]
        self.assertEqual((result["score"], result["max_score"]), (9.0, 9.0))
        self.assertTrue(result["submitted_at"])

        # 10. The results feed mastery and the plan
        mastery = store.mastery("XY101")
        self.assertGreater(mastery["floods"], floods_after_practice)
        self.go(app, PLAN)
        self.assertNotEqual(app.metric[0].value, first_readiness)
        self.assertEqual(len(app.exception), 0)


class LoggedInFlowTest(LoginTestCase, StudentFlow):
    """As on the deployed app: a new account by emailed code, data in the (fake) database."""

    def setUp(self):
        super().setUp()
        self.store.topic_rows, self.store.question_rows = TOPICS, PRACTICE_ROWS
        self.store.lesson_rows, self.store.mock_rows = LESSONS, [PAPER]
        self.store.now = START

    def study_store(self):
        return self.store

    def enter(self):
        app = self.start(PLAN)
        app.text_input(key="code_username").input("TestStudent9")
        self.click(app, "Email me a code")
        app.text_input[2].input(CODE)
        app.text_input[3].input(PASSWORD)
        app.text_input[4].input(PASSWORD)
        self.click(app, "Set password and log in")
        self.assertEqual(self.accounts.passwords, {EMAIL: PASSWORD})
        self.assertEqual(self.store.students, ["teststudent9"])
        return app

    def test_the_whole_flow(self):
        super().test_the_whole_flow()
        self.assertEqual(self.store.used, 1)  # the one question counted against the daily cap
        self.assertEqual(self.store.errors, [])


class LaptopFlowTest(AppTestCase, StudentFlow):
    """Laptop mode: no login, the published copies and a local study file."""

    def setUp(self):
        super().setUp()
        PublishedCopy(config.TOPICS_DIR).save("XY101", TOPICS, QUESTIONS)
        PublishedLessons(config.LESSONS_DIR).save("XY101", LESSONS)
        PublishedQuestions(config.PRACTICE_DIR).save("XY101", PRACTICE_ROWS)
        PublishedMocks(config.MOCK_DIR).save("XY101", [PAPER])
        self.patch(LaptopStore, "start_mock", test_mock_page.LaptopMockTest.start_at(self, LaptopStore.start_mock))

    def study_store(self):
        return LaptopStore(config.TOPICS_DIR, config.LESSONS_DIR, config.PRACTICE_DIR, config.LAPTOP_STUDY_FILE,
                           config.MOCK_DIR)

    def enter(self):
        return self.start(PLAN)


if __name__ == "__main__":
    import unittest

    unittest.main()
