"""The lesson review page, run with Streamlit's test runner on invented lessons."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.lessons import lesson
from preppath.topics import graph
from preppath.topics.graph import Topic, TopicGraph
from tests.lessons.test_lesson import GOOD, PASSAGES

APP = str(config.ROOT / "scripts" / "lessons_app.py")


def record(passages):
    return [{k: v for k, v in vars(p).items() if k != "text"} for p in passages]


class LessonsAppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        graph.save(TopicGraph("XY101", [
            Topic("rain", "Rainfall", "Intro", "d", []),
            Topic("infiltration", "Infiltration", "Intro", "d", ["rain"]),
        ], "draft", []), data / "topics" / "XY101.json")
        for name, value in (("DATA_DIR", data), ("TOPICS_DIR", data / "topics"),
                            ("LESSONS_DIR", data / "lessons")):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.paths = {}
        for topic_id, content, notes in (("infiltration", GOOD, []),
                                         ("rain", dict(GOOD, solved_example=None), ["formula 1: 9 not found"])):
            path = lesson.lesson_file("XY101", topic_id)
            lesson.save(lesson.Lesson("XY101", topic_id, "detailed", content, record(PASSAGES),
                                      "m", "2026-12-03", notes), path)
            self.paths[topic_id] = path

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.assertEqual(len(app.exception), 0, app.exception)
        return app

    def decide(self, app, status, note=""):
        app.radio[0].set_value(status)
        app.text_area[0].set_value(note)
        next(b for b in app.button if b.label == "Save and next").click().run()
        self.assertEqual(len(app.exception), 0, app.exception)

    def test_lessons_in_study_order_with_notes_and_passages(self):
        app = self.start()
        self.assertIn("0 of 2 approved", app.get("progress")[0].proto.text)
        self.assertEqual(app.subheader[0].value, "Rainfall")  # study order, not file order
        self.assertEqual(app.warning[0].value, "Check: formula 1: 9 not found")
        text = " ".join(m.value for m in app.markdown)
        self.assertIn("Infiltration decides how much rain becomes runoff. \\[1\\]", text)
        self.assertIn("\\[1\\] L7.pdf, page 3 \\(slides, 2025\\) · [open in Drive]"
                      "(https://drive.google.com/file/d/d1/view)", text)
        self.assertEqual([e.label for e in app.expander], ["[1] L7.pdf, page 3", "[2] Tut.pdf, page 1"])

    def test_approve_moves_on_and_redo_needs_a_note(self):
        app = self.start()
        self.decide(app, lesson.APPROVED)
        self.assertEqual(lesson.load(self.paths["rain"]).status, "approved")
        self.assertEqual(app.subheader[0].value, "Infiltration")
        self.decide(app, lesson.REDO)
        self.assertIn("a redo needs a note", app.error[0].value)
        self.assertEqual(lesson.load(self.paths["infiltration"]).status, "unreviewed")
        self.decide(app, lesson.REDO, "Add the units of k.")
        saved = lesson.load(self.paths["infiltration"])
        self.assertEqual((saved.status, saved.review_note), ("redo", "Add the units of k."))

    def test_no_lessons_yet(self):
        for path in self.paths.values():
            path.unlink()
        app = self.start()
        self.assertIn("No lessons yet", app.info[0].value)


if __name__ == "__main__":
    unittest.main()
