"""The practice review page, run with Streamlit's test runner on invented questions and hints."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.practice import hints, questions as practice
from preppath.topics import graph, papers
from preppath.topics.graph import Topic, TopicGraph
from tests.lessons.test_lessons_app import record
from tests.lessons.test_lesson import PASSAGES
from tests.practice.test_questions import mcq, numerical

APP = str(config.ROOT / "scripts" / "practice_app.py")


def entry(item, qid, status=practice.UNREVIEWED, notes=()):
    return {**item, "question_id": qid, "notes": list(notes), "status": status, "review_note": ""}


class PracticeAppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        topic_graph = TopicGraph("XY101", [Topic("rain", "Rainfall", "Intro", "d", []),
                                           Topic("infiltration", "Infiltration", "Intro", "d", ["rain"])],
                                 "draft", [])
        graph.save(topic_graph, data / "topics" / "XY101.json")
        for name, value in (("DATA_DIR", data), ("TOPICS_DIR", data / "topics"),
                            ("PRACTICE_DIR", data / "practice")):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        papers.save_questions([papers.Question(
            "quiz-2025-q1", "d1", "Quiz.pdf", "quiz", "2025", 2, "1(a)", 5.0, "numerical", ["infiltration"],
            "f0 = 6.5 cm/h and fc = 1.2 cm/h. Find f at 0.5 h.", "Key: 1.85 cm/h", True)],
            data / "topics" / "XY101_questions.csv")
        self.paths = {}
        for topic_id, items in (
                ("infiltration", [entry(mcq(), "infiltration-g1"),
                                  entry(numerical(answer=0.883), "infiltration-g2",
                                        notes=["the calculation gives 0.08833, not the stated answer 0.883"])]),
                ("rain", [entry(mcq(), "rain-g1")])):
            path = practice.questions_file("XY101", topic_id)
            practice.save(practice.TopicQuestions("XY101", topic_id, items, record(PASSAGES), "m", "2026-12-03"),
                          path)
            self.paths[topic_id] = path
        self.hint_path = hints.hints_file("XY101", "infiltration")
        hints.save(hints.TopicHints("XY101", "infiltration", [{
            "question_id": "quiz-2025-q1", "hint": "Use Horton's equation.", "next_step": "Put in the rates.",
            "cites": [1], "notes": [], "status": practice.UNREVIEWED, "review_note": ""}],
            record(PASSAGES), "m", "2026-12-03"), self.hint_path)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.ok(app)
        return app

    def ok(self, app):
        self.assertEqual(len(app.exception), 0, app.exception)

    def save(self, app):
        next(b for b in app.button if b.label == "Save and next").click().run()
        self.ok(app)

    def text(self, app):
        return " ".join(m.value for m in app.markdown)

    def test_questions_in_study_order_with_answers_calculator_and_notes(self):
        app = self.start()
        self.assertIn("0 of 3 approved", app.get("progress")[0].proto.text)
        self.assertEqual(app.subheader[0].value, "Rainfall")  # study order
        app.selectbox[1].set_value(1).run()
        self.assertEqual(app.subheader[0].value, "Infiltration")
        text = self.text(app)
        self.assertIn("✓ The final rate", text)
        self.assertIn("our calculator gives 0.0883333", text)
        self.assertIn("**Full solution:** \\(6.5 - 1.2\\) / 60", text)
        self.assertEqual(app.warning[0].value,
                         "Check: the calculation gives 0.08833, not the stated answer 0.883")
        self.assertIn("Cites: \\[1\\] L7.pdf, page 3; \\[2\\] Tut.pdf, page 1", [c.value for c in app.caption])

    def test_decisions_are_saved_per_question_and_redo_needs_a_note(self):
        app = self.start()
        app.selectbox[1].set_value(1).run()
        app.radio(key="status-Generated questions-infiltration-g1").set_value(practice.APPROVED)
        app.radio(key="status-Generated questions-infiltration-g2").set_value(practice.REDO)
        self.save(app)
        self.assertIn("a redo needs a note", app.error[0].value)
        self.assertEqual(practice.load(self.paths["infiltration"]).questions[0]["status"], "unreviewed")
        app.text_input(key="note-Generated questions-infiltration-g2").input("Fix the answer: 0.0883.")
        self.save(app)
        saved = practice.load(self.paths["infiltration"]).questions
        self.assertEqual([(q["status"], q["review_note"]) for q in saved],
                         [("approved", ""), ("redo", "Fix the answer: 0.0883.")])
        self.assertIn("Saved Infiltration", app.success[0].value)

    def test_hints_show_the_paper_and_its_answer_key(self):
        app = self.start()
        app.radio(key="kind").set_value("Past-paper hints").run()
        self.ok(app)
        self.assertEqual(app.subheader[0].value, "Infiltration")
        self.assertIn("f0 = 6.5 cm/h and fc = 1.2 cm/h", self.text(app))
        self.assertIn("The paper's answer (never sent to the model): Key: 1.85 cm/h",
                      [c.value for c in app.caption])
        app.radio(key="status-Past-paper hints-quiz-2025-q1").set_value(practice.APPROVED)
        self.save(app)
        self.assertEqual(hints.load(self.hint_path).hints[0]["status"], "approved")

    def test_nothing_yet(self):
        for path in self.paths.values():
            path.unlink()
        self.hint_path.unlink()
        app = self.start()
        self.assertIn("No practice material yet", app.info[0].value)


if __name__ == "__main__":
    unittest.main()
