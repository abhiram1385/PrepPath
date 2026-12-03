"""The topics screen, with invented topics and questions, in laptop mode (the
published copy) and logged in (the store)."""

import tempfile
from pathlib import Path

from preppath import config
from preppath.lessons.publish import PublishedLessons
from preppath.topics.publish import PublishedCopy
from tests.test_app import EMAIL, PASSWORD, AppTestCase, LoginTestCase


def topic(topic_id, name, order, weight, coverage, prerequisites=(), papers_total=4, marks=0.0):
    return {"course_code": "XY101", "topic_id": topic_id, "name": name, "unit": "Unit 1",
            "description": f"About *{name}*", "prerequisite_ids": list(prerequisites),
            "study_order": order, "pyq_weight": weight, "pyq_raw_share": weight,
            "pyq_marks": marks, "pyq_questions": 1 if marks else 0, "pyq_papers": 1 if marks else 0,
            "pyq_papers_total": papers_total, "coverage": coverage,
            "coverage_detail": "3 slide or note chunks in 1 file; 0 other chunks"}


TOPICS = [topic("rain", "Rain", 1, 0.2, "covered"),
          topic("floods", "Floods", 2, 0.7, "partial", ["rain"], marks=7),
          topic("wells", "Wells", 3, 0.1, "missing")]
QUESTIONS = [{"course_code": "XY101", "question_id": "q1", "exam_type": "quiz", "year": "2025",
              "number": "2(b)", "marks": 7.0, "type": "numerical", "topic_ids": ["floods"],
              "text": "Find the [peak](http://x) flow.\nOption one\nOption two",
              "solution": "Q = 12 m3/s",
              "file_name": "Quiz.pdf", "page": 2}]
LESSONS = [{"course_code": "XY101", "lesson_id": "floods.detailed", "topic_id": "floods",
            "version": "detailed", "model": "m", "generated": "2026-12-03",
            "content": {"why_it_matters": [{"text": "Floods *damage* towns.", "cites": [1]}],
                        "explanation": [{"text": "Peak flow follows rain.", "cites": [1]}],
                        "formulas": [], "solved_example": None,
                        "quick_check": [{"question": "What follows rain?", "answer": "Peak flow.",
                                         "cites": [1]}],
                        "sources_differ": [], "not_covered": "No formula is given."},
            "passages": [{"number": 1, "chunk_id": "c1", "drive_id": "abc_1", "file_name": "L5.pdf",
                          "page": 4, "year": "2025", "doc_type": "slides", "heading": "Floods"}]}]


class TopicPageChecks:
    def open_topics(self, app):
        app.sidebar.radio(key="page").set_value("Topics").run()
        self.ok(app)

    def check_page(self, app):
        self.assertEqual(app.title[0].value, "Topics")
        self.assertIn("only 4 past papers", app.info[0].value)
        rows = app.dataframe[0].value
        self.assertEqual(list(rows["Topic"]), ["Rain", "Floods", "Wells"])
        self.assertEqual(list(rows["Coverage"]), ["Covered", "Partly covered", "Not covered"])
        self.assertEqual([e.label for e in app.main.expander], ["1. Rain", "2. Floods", "3. Wells"])
        self.assertTrue(any("1 lessons · 1 past-paper questions" in c.value for c in app.caption))
        text = self.markdown(app)
        self.assertEqual(text.count("#### Lesson"), 1)  # only Floods has an approved lesson
        self.assertIn(r"Floods \*damage\* towns. \[1\]", text)
        self.assertIn(r"**Not in the course material:** No formula is given.", text)
        self.assertIn(r"\[1\] L5.pdf, page 4 \(slides, 2025\) · [open in Drive]"
                      "(https://drive.google.com/file/d/abc_1/view)", text)
        self.assertNotIn("Peak flow.", text)  # quick-check answers hidden until asked
        app.toggle(key="answers_floods").set_value(True).run()
        self.assertIn("Answer: Peak flow.", self.markdown(app))
        self.assertIn(r"About \*Floods\*", text)  # shown as written, not as Markdown
        self.assertIn("**Study first:** Rain", text)
        self.assertIn(r"Find the \[peak\]\(http://x\) flow." "  \nOption one  \nOption two", text)
        self.assertTrue(any("7 marks · numerical" in c.value for c in app.caption))
        self.assertNotIn("Q = 12", text)
        app.toggle(key="solution_floods_q1").set_value(True).run()
        self.assertIn("Q = 12 m3/s", self.markdown(app))
        app.radio(key="topics_order").set_value("PYQ weight").run()
        self.assertEqual(list(app.dataframe[0].value["Topic"]), ["Floods", "Rain", "Wells"])


class LaptopTopicsTest(AppTestCase, TopicPageChecks):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.patch(config, "TOPICS_DIR", Path(folder.name))
        self.patch(config, "LESSONS_DIR", Path(folder.name) / "lessons")

    def test_published_copy_is_shown(self):
        PublishedCopy(config.TOPICS_DIR).save("XY101", TOPICS, QUESTIONS)
        PublishedLessons(config.LESSONS_DIR).save("XY101", LESSONS)
        app = self.start()
        self.open_topics(app)
        self.check_page(app)

    def test_nothing_published_yet(self):
        app = self.start()
        self.open_topics(app)
        self.assertIn("No topics are published", app.info[0].value)

    def test_no_reviewed_papers_message(self):
        PublishedCopy(config.TOPICS_DIR).save(
            "XY101", [dict(t, pyq_papers_total=0) for t in TOPICS], [])
        app = self.start()
        self.open_topics(app)
        self.assertIn("No past-paper questions are reviewed yet", app.info[0].value)


class LoggedInTopicsTest(LoginTestCase, TopicPageChecks):
    def setUp(self):
        super().setUp()
        self.accounts.passwords[EMAIL] = PASSWORD

    def test_students_read_topics_from_the_store(self):
        self.store.topic_rows, self.store.question_rows = TOPICS, QUESTIONS
        self.store.lesson_rows = LESSONS
        app = self.start()
        self.log_in(app)
        self.open_topics(app)
        self.check_page(app)

    def test_database_failure_is_shown(self):
        app = self.start()
        self.log_in(app)
        self.store.fail = True
        self.open_topics(app)
        self.assertIn("could not be reached", app.error[0].value)
