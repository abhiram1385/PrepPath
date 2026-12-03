"""The Phase 7 screens (Today's plan, Practice, Learn's "studied" button), run in
laptop mode on an invented course with the laptop store; then the same flow
logged in, with the fake Supabase store."""

import json
from datetime import timedelta

from app import study
from app.study import LEARN, PLAN, PRACTICE
from preppath import config
from preppath.lessons.publish import PublishedLessons
from preppath.practice.laptop import LaptopStore
from preppath.practice.publish import PublishedQuestions
from preppath.topics.publish import PublishedCopy
from tests.test_app import EMAIL, PASSWORD, AppTestCase, LoginTestCase
from tests.test_topics_page import LESSONS, QUESTIONS, TOPICS


def generated(qid, topic_id, text, options=(), correct=None, answer=None, unit="", quick=False):
    return {"course_code": "XY101", "question_id": qid, "source": "generated", "exam_type": "none",
            "year": "", "number": "G1", "marks": None, "type": "objective" if options else "numerical",
            "topic_ids": [topic_id], "text": text, "solution": "Worked solution.", "file_name": "L1.pdf",
            "page": 3, "drive_id": "abc_1", "reviewed": True, "quick": quick, "options": list(options),
            "correct": correct, "answer": answer, "unit": unit, "hint": "Think about the rate.",
            "next_step": "Multiply rate by area.",
            "sources": [{"file_name": "L1.pdf", "page": 3, "drive_id": "abc_1"}]}


PAST = [dict(q, quick=False, options=[], correct=None, answer=None, unit="", hint="", next_step="", sources=[])
        for q in QUESTIONS]
PRACTICE_ROWS = [
    generated("rain-g1", "rain", "Rain is measured in?", ["mm", "kg"], 0, quick=True),
    generated("floods-g1", "floods", "Floods follow?", ["Rain", "Drought"], 0, quick=True),
    generated("floods-g3", "floods", "Find the peak flow.", answer=12.0, unit="m3/s"),
    *PAST,
]


class StudyPageChecks:
    def study_store(self):
        raise NotImplementedError

    def open(self, app, page):
        app.sidebar.radio(key="page").set_value(page).run()
        self.ok(app)

    def button(self, app, key):
        app.button(key=key).click().run()
        self.ok(app)

    def test_setup_diagnostic_and_todays_plan(self):
        app = self.started(PLAN)
        self.assertEqual(app.title[0].value, "Today's plan")
        app.date_input[0].set_value(study.today() + timedelta(days=10))
        app.number_input[0].set_value(3.0)
        next(b for b in app.button if b.label == "Save").click().run()
        self.ok(app)
        self.assertEqual(app.subheader[0].value, "Diagnostic: about 10 minutes")
        self.assertEqual(len(app.main.radio), 2)  # rain and floods have a quick question; wells has none
        app.radio(key="diag_rain-g1").set_value("mm")
        app.radio(key="diag_floods-g1").set_value("Not studied yet")
        self.click(app, "Finish the diagnostic")
        store = self.study_store()
        self.assertEqual(store.mastery("XY101"), {"rain": 1.0, "floods": 0.0, "wells": 0.0})
        self.assertEqual([(a["topic_id"], a["kind"], a["score"]) for a in store.attempts("XY101")],
                         [("rain", "diagnostic", 1.0), ("floods", "diagnostic", 0.0)])
        self.assertEqual(app.metric[0].value, "20%")  # readiness: rain's weight 0.2 × mastery 1
        self.assertEqual(app.metric[1].value, "10")
        text = self.markdown(app)
        # Rain first (Floods builds on it), the minimum time as it is mastered, practice only (no lesson);
        # Floods has a lesson and more time; Wells has no lesson and no questions, so it is left out
        self.assertIn("**Practise:** Rain · 30 min", text)
        self.assertNotIn("**Learn:** Rain", text)
        self.assertIn("**Learn:** Floods · 72 min", text)
        self.assertLess(text.index("Rain"), text.index("Floods"))
        self.assertIn("Not in the plan, as there is no lesson or practice for it yet: Wells",
                      " ".join(c.value for c in app.caption))
        self.button(app, "task_1")
        self.assertEqual(app.title[0].value, "Learn")
        self.assertEqual(app.session_state["learn_topic"], "floods")

    def planned(self, hours=1, days=10):
        store = self.study_store()
        store.save_study_settings("XY101", exam_date=study.today() + timedelta(days=days), daily_hours=hours)
        store.save_study_settings("XY101", diagnostic_done=True)
        return self.started(PLAN)

    def hours_today(self, app, hours):
        next(n for n in app.number_input if n.label == "Hours you can study today").set_value(hours)
        self.click(app, "Save for today")

    def test_different_hours_today_only(self):
        app = self.planned(hours=1)
        self.assertIn("**Practise:** Rain · 60 min", self.markdown(app))  # 1 hour a day
        self.hours_today(app, 3)
        text = self.markdown(app)
        self.assertIn("**Practise:** Rain · 180 min", text)  # today only
        self.assertIn("Today: 3 hours, changed for today only (usually 1).", [c.value for c in app.caption])
        settings = self.study_store().study_settings("XY101")
        self.assertEqual((settings["today_date"], settings["today_hours"]), (study.today().isoformat(), 3.0))
        self.click(app, "Back to my usual 1 hours")
        self.assertIn("**Practise:** Rain · 60 min", self.markdown(app))
        self.hours_today(app, 0)
        self.assertIn("A day off: nothing planned for today.", self.markdown(app))

    def test_hours_changed_on_an_earlier_day_no_longer_count(self):
        store = self.study_store()
        store.save_study_settings("XY101", exam_date=study.today() + timedelta(days=10), daily_hours=1)
        store.save_study_settings("XY101", diagnostic_done=True, today_date=study.today() - timedelta(days=1),
                                  today_hours=0)
        app = self.started(PLAN)
        self.assertIn("**Practise:** Rain · 60 min", self.markdown(app))

    def test_want_to_do_more_today(self):
        app = self.planned(hours=1)
        self.assertIn("Want to do more today?", [e.label for e in app.expander])
        self.button(app, "more_0")  # the next day's first task: the rest of Rain's practice
        self.assertEqual(app.title[0].value, "Practice")
        self.assertEqual(app.selectbox(key="practice_topic").value, "rain")

    def test_skip_the_diagnostic(self):
        self.study_store().save_study_settings("XY101", exam_date=study.today() + timedelta(days=5), daily_hours=2)
        app = self.started(PLAN)
        self.click(app, "Skip it: start every topic at 0")
        self.assertEqual(self.study_store().mastery("XY101"), {"rain": 0.0, "floods": 0.0, "wells": 0.0})
        self.assertEqual(app.metric[0].value, "0%")

    def test_right_answer_raises_mastery(self):
        app = self.started(PRACTICE)
        app.selectbox(key="practice_topic").set_value("floods").run()
        self.assertTrue(any(c.value.startswith("Practice question made from your course material")
                            for c in app.caption))
        app.radio(key="answer_floods-g1").set_value("Rain").run()
        self.button(app, "check_floods-g1")
        self.assertEqual(app.success[0].value, "Right. Your mastery of this topic is now 30%.")
        self.assertEqual(self.study_store().mastery("XY101"), {"floods": 0.3})

    def test_trace_before_any_plan_names_the_gap_only(self):
        app = self.started(PRACTICE)
        app.selectbox(key="practice_topic").set_value("floods").run()
        app.text_input(key="answer_floods-g3").input("5").run()
        self.button(app, "check_floods-g3")
        app.radio(key="trace_rain-g1").set_value("kg").run()
        self.button(app, "trace_check_rain-g1")
        self.assertIn("Set your exam date on Today's plan", app.success[0].value)
        self.assertIsNone(self.study_store().study_settings("XY101"))

    def test_hint_ladder_and_a_wrong_answer_starts_the_trace(self):
        self.study_store().save_study_settings("XY101", exam_date=study.today() + timedelta(days=5), daily_hours=2)
        app = self.started(PRACTICE)
        app.selectbox(key="practice_topic").set_value("floods").run()
        self.button(app, "ladder_floods-g3")
        self.assertIn("**Hint:** Think about the rate.", self.markdown(app))
        self.assertNotIn("Worked solution.", self.markdown(app))
        self.button(app, "ladder_floods-g3")
        self.button(app, "ladder_floods-g3")
        self.assertIn("**Full solution:** Worked solution.", self.markdown(app))
        app.text_input(key="answer_floods-g3").input("5").run()
        self.button(app, "check_floods-g3")
        # the trace: one quick question on Rain, which Floods builds on
        self.assertEqual(app.subheader[0].value, "Let's find where the gap starts")
        app.radio(key="trace_rain-g1").set_value("kg").run()
        self.button(app, "trace_check_rain-g1")
        self.assertEqual(app.success[0].value, "The gap starts at **Rain**. Your plan now puts it first, right after anything it builds on.")
        self.assertEqual(app.selectbox(key="practice_topic").value, "floods")  # back where the student was
        store = self.study_store()
        self.assertEqual(store.study_settings("XY101")["focus_topic"], "rain")
        self.assertEqual([(a["question_id"], a["kind"], a["score"], a["hints_used"])
                          for a in store.attempts("XY101")],
                         [("floods-g3", "practice", 0.0, 3), ("rain-g1", "trace", 0.0, 0)])

    def test_a_typed_answer_must_be_a_number(self):
        app = self.started(PRACTICE)
        app.selectbox(key="practice_topic").set_value("floods").run()
        app.text_input(key="answer_floods-g3").input("twelve").run()
        self.button(app, "check_floods-g3")
        self.assertIn("Type a number", app.error[0].value)
        app.text_input(key="answer_floods-g3").input("12.1").run()  # within the 2% tolerance
        self.button(app, "check_floods-g3")
        self.assertIn("Right.", app.success[0].value)

    def test_past_paper_answers_are_self_marked(self):
        app = self.started(PRACTICE)
        app.selectbox(key="practice_topic").set_value("floods").run()
        self.assertFalse(any(r.label.startswith("How did you do") for r in app.radio))  # answer not shown yet
        self.button(app, "ladder_q1")
        self.assertIn("**The paper's answer:** Q = 12 m3/s", self.markdown(app))
        app.radio(key="self_q1").set_value("Partly").run()
        self.button(app, "check_q1")
        self.assertEqual(self.study_store().attempts("XY101")[0]["self_marked"], True)
        self.assertEqual(self.study_store().mastery("XY101"), {"floods": 0.15})

    def test_mark_a_lesson_studied(self):
        app = self.started(LEARN)
        self.button(app, "read_floods")
        self.assertEqual(self.study_store().lessons_read("XY101"), {"floods"})
        self.assertIn("You marked this lesson as studied", " ".join(c.value for c in app.caption))


class LaptopStudyTest(AppTestCase, StudyPageChecks):
    def setUp(self):
        super().setUp()
        PublishedCopy(config.TOPICS_DIR).save("XY101", TOPICS, QUESTIONS)
        PublishedLessons(config.LESSONS_DIR).save("XY101", LESSONS)
        PublishedQuestions(config.PRACTICE_DIR).save("XY101", PRACTICE_ROWS)

    def study_store(self):
        return LaptopStore(config.TOPICS_DIR, config.LESSONS_DIR, config.PRACTICE_DIR, config.LAPTOP_STUDY_FILE,
                           config.MOCK_DIR)

    def started(self, page):
        return self.start(page)

    def test_study_data_stays_in_the_local_file(self):
        self.started(PLAN)
        self.study_store().save_mastery("XY101", {"rain": 0.123456})
        saved = json.loads(config.LAPTOP_STUDY_FILE.read_text(encoding="utf-8"))
        self.assertEqual(saved["mastery"], {"XY101": {"rain": 0.1235}})

    def test_without_published_practice_the_past_papers_are_used(self):
        config.PRACTICE_DIR.joinpath("XY101_published.json").unlink()
        self.assertEqual([q["question_id"] for q in self.study_store().questions("XY101")], ["q1"])


class LoggedInStudyTest(LoginTestCase, StudyPageChecks):
    def study_store(self):
        return self.store

    def setUp(self):
        super().setUp()
        self.accounts.passwords[EMAIL] = PASSWORD
        self.store.topic_rows, self.store.question_rows = TOPICS, PRACTICE_ROWS
        self.store.lesson_rows = LESSONS

    def started(self, page):
        app = self.start(page)
        self.log_in(app)
        return app

    def test_database_failure_is_shown(self):
        app = self.started(PLAN)
        self.store.fail = True
        app.run()
        self.assertIn("could not be reached", app.error[0].value)
