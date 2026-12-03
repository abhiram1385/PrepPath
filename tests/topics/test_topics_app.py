"""The topic review page, run with Streamlit's test runner on an invented graph."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.topics import graph
from preppath.topics.graph import Topic, TopicGraph

APP = str(config.ROOT / "scripts" / "topics_app.py")


class TopicsAppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        courses = data / "courses.json"
        courses.write_text(json.dumps({"courses": [
            {"code": "XY101", "name": "X", "drive_folders": ["https://drive.google.com/drive/folders/abc"]}
        ]}), encoding="utf-8")
        self.path = data / "topics" / "XY101.json"
        graph.save(TopicGraph("XY101", [
            Topic("cycle", "Water cycle", "Intro", "d", [], ["L1.pdf"]),
            Topic("rain", "Rainfall", "Intro", "d", ["cycle"], ["L2.pdf"]),
            Topic("floods", "Floods", "Floods", "d", ["rain"]),
        ], "draft by m", ["a note"]), self.path)
        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", data),
                            ("TOPICS_DIR", data / "topics")):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.assertEqual(len(app.exception), 0, app.exception)
        return app

    def save(self, app):
        next(b for b in app.button if b.label == "Save and next").click().run()
        self.assertEqual(len(app.exception), 0, app.exception)

    def prerequisites(self, app):
        return next(m for m in app.multiselect if m.label.startswith("Prerequisites"))

    def test_overview_and_first_topic(self):
        app = self.start()
        self.assertIn("0 of 3 topics reviewed", app.get("progress")[0].proto.text)
        self.assertEqual(app.subheader[0].value, "Water cycle")
        self.assertIn("needed by: Rainfall", app.caption[1].value)
        self.assertEqual(len(app.error), 0)

    def test_review_and_edit_saves_and_moves_on(self):
        app = self.start()
        next(t for t in app.text_input if t.label == "Name").set_value("Hydrologic cycle")
        next(c for c in app.checkbox if c.label.startswith("Reviewed")).check()
        self.save(app)
        saved = graph.load(self.path)
        self.assertEqual(saved.topics[0].name, "Hydrologic cycle")
        self.assertTrue(saved.topics[0].reviewed)
        self.assertEqual(saved.notes, ["a note"])
        self.assertEqual(app.subheader[0].value, "Rainfall")
        self.assertTrue(any("Saved Hydrologic cycle" in s.value for s in app.success))

    def test_a_loop_is_refused_and_nothing_is_saved(self):
        app = self.start()
        self.prerequisites(app).set_value(["floods"])  # cycle -> floods -> rain -> cycle
        self.save(app)
        self.assertTrue(any("Prerequisite loop" in e.value for e in app.error))
        self.assertEqual(graph.load(self.path).topics[0].prerequisites, [])

    def test_delete_removes_links_to_the_topic(self):
        app = self.start()
        self.assertTrue(next(b for b in app.button if b.label == "Delete topic").disabled)
        next(c for c in app.checkbox if c.label.startswith("I want to delete")).check().run()
        next(b for b in app.button if b.label == "Delete topic").click().run()
        saved = graph.load(self.path)
        self.assertEqual([t.topic_id for t in saved.topics], ["rain", "floods"])
        self.assertEqual(saved.topics[0].prerequisites, [])

    def test_add_a_topic(self):
        app = self.start()
        next(t for t in app.text_input if t.label == "Name of the new topic").set_value("Groundwater")
        next(t for t in app.text_input if t.label == "Unit").set_value("Groundwater")
        next(b for b in app.button if b.label == "Add").click().run()
        saved = graph.load(self.path)
        self.assertEqual(saved.topics[-1].topic_id, "groundwater")
        self.assertEqual(app.subheader[0].value, "Groundwater")


if __name__ == "__main__":
    unittest.main()
