"""The hand-labelling page, run with Streamlit's test runner on invented files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.ingest import models, pipeline, review
from preppath.ingest.store import Store

APP = str(config.ROOT / "scripts" / "label_app.py")


class LabelAppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        courses = self.data / "courses.json"
        link = "https://drive.google.com/drive/folders/abc"
        courses.write_text(
            json.dumps(
                {"courses": [{"code": "XY101", "name": "X", "drive_folders": [link]}]}
            ),
            encoding="utf-8",
        )
        self.files = pipeline.CourseFiles("XY101", self.data)
        with Store(self.files.database) as store:
            for number in (1, 2):
                drive_id = f"f{number}"
                store.upsert_remote(
                    "XY101",
                    models.RemoteFile(
                        drive_id,
                        f"Paper {number}.pdf",
                        f"XY101/MidSem/Paper {number}.pdf",
                        "application/pdf",
                        "2025-01-01T00:00:00Z",
                    ),
                )
                store.mark_downloaded("XY101", drive_id, f"raw/{drive_id}.pdf", f"h{number}")
                store.save_label(
                    "XY101",
                    models.Label(drive_id, "lab", "quiz", "2019", 0.9, reason="SECRET"),
                )
            review.write_label_sheet(store, "XY101", self.files.label_sheet)

        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.data)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.assertEqual(len(app.exception), 0, app.exception)
        return app

    def box(self, app, label):
        return next(b for b in app.selectbox if b.label == label)

    def page_text(self, app):
        parts = [e.value for e in (*app.markdown, *app.caption, *app.subheader)]
        parts += [str(b.value) for b in app.selectbox]
        return " ".join(str(p) for p in parts)

    def test_predictions_are_never_shown(self):
        app = self.start()
        text = self.page_text(app)
        self.assertIn("Paper 1.pdf", text)
        for guess in ("SECRET", "2019", "0.9"):
            self.assertNotIn(guess, text)
        self.assertEqual(self.box(app, "What is it?").value, "")

    def test_saving_writes_the_sheet_and_moves_on(self):
        app = self.start()
        self.box(app, "What is it?").set_value("solution")
        self.box(app, "Which exam?").set_value("midsem")
        self.box(app, "Which year did the course run?").set_value("2024")
        next(b for b in app.button if b.label == "Save and next").click().run()
        self.assertEqual(len(app.exception), 0, app.exception)

        rows = review.load_label_sheet(self.files.label_sheet)
        self.assertEqual(
            [rows["f1"][f] for f in ("doc_type", "exam_type", "year")],
            ["solution", "midsem", "2024"],
        )
        self.assertEqual(rows["f2"]["doc_type"], "")
        self.assertIn("Paper 2.pdf", self.page_text(app))
        self.assertIn("1 of 2 files labelled", app.get("progress")[0].proto.text)

    def test_incomplete_answer_is_not_saved(self):
        app = self.start()
        self.box(app, "What is it?").set_value("solution")
        next(b for b in app.button if b.label == "Save and next").click().run()
        self.assertTrue(any("Not saved" in e.value for e in app.error))
        rows = review.load_label_sheet(self.files.label_sheet)
        self.assertEqual(rows["f1"]["doc_type"], "")

    def test_reopening_starts_at_the_first_unlabelled_file(self):
        review.save_hand_label(self.files.label_sheet, "f1", "pyq", "midsem", "2024")
        app = self.start()
        self.assertIn("Paper 2.pdf", self.page_text(app))


if __name__ == "__main__":
    unittest.main()
