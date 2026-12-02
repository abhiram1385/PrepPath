"""The review page, run with Streamlit's test runner on invented files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.ingest import models, pipeline, review
from preppath.ingest.store import Store

APP = str(config.ROOT / "scripts" / "review_app.py")


class ReviewAppTest(unittest.TestCase):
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
        invented = (
            ("f1", "Paper 1.pdf", "pyq", []),
            ("f2", "Scan 2.pdf", "solution", ["unchecked_scan"]),
            ("f3", "Book 3.pdf", "book", []),
        )
        with Store(self.files.database) as store:
            for drive_id, name, doc_type, flags in invented:
                sha = f"h-{drive_id}"
                store.upsert_remote(
                    "XY101",
                    models.RemoteFile(
                        drive_id,
                        name,
                        f"XY101/{drive_id}/{name}",  # keeps the files in order
                        "application/pdf",
                        "2025-01-01T00:00:00Z",
                    ),
                )
                store.mark_downloaded("XY101", drive_id, f"raw/{drive_id}.pdf", sha)
                store.save_label(
                    "XY101",
                    models.Label(drive_id, doc_type, "midsem", "2024", 0.8, reason="r"),
                )
                store.save_analysis(
                    "XY101", models.Analysis(drive_id, sha, True, flags=flags)
                )
            pipeline.write_review(store, "XY101", self.files)

        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.data)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.assertEqual(len(app.exception), 0, app.exception)
        return app

    def text(self, app):
        parts = [e.value for e in (*app.markdown, *app.caption, *app.subheader)]
        return " ".join(str(p) for p in parts)

    def save(self, app):
        next(b for b in app.button if b.label == "Save and next").click().run()
        self.assertEqual(len(app.exception), 0, app.exception)

    def approve(self, app):
        next(r for r in app.radio if r.label == "Use this file in PrepPath?").set_value(
            "yes"
        )

    def test_shows_the_file_and_the_rules_guess(self):
        app = self.start()
        text = self.text(app)
        self.assertIn("Paper 1.pdf", text)
        self.assertIn("The rules guessed: pyq · midsem · 2024", text)
        self.assertIn("0 of 3 files reviewed", app.get("progress")[0].proto.text)

    def test_approving_saves_and_moves_on(self):
        app = self.start()
        self.approve(app)
        self.save(app)
        rows = review.load_review(self.files.review_csv)
        self.assertEqual(rows["f1"]["approved"], "yes")
        self.assertTrue(rows["f1"]["reviewed"])
        self.assertEqual(rows["f2"]["reviewed"], "")
        self.assertIn("Scan 2.pdf", self.text(app))
        self.assertTrue(any("approved" in s.value for s in app.success))

    def test_a_flagged_file_needs_the_tick(self):
        app = self.start()
        next(b for b in app.button if b.label == "Next →").click().run()
        self.assertTrue(any("check it before approving" in w.value for w in app.warning))
        self.approve(app)
        self.save(app)
        self.assertTrue(any("tick the box" in e.value for e in app.error))
        self.assertEqual(review.load_review(self.files.review_csv)["f2"]["approved"], "no")

        app.checkbox[0].check()
        self.approve(app)
        self.save(app)
        self.assertEqual(review.load_review(self.files.review_csv)["f2"]["approved"], "yes")

    def test_a_book_is_refused(self):
        app = self.start()
        box = next(b for b in app.selectbox if b.label.startswith("Go to file"))
        box.set_value(2).run()
        self.assertTrue(any("books stay out" in e.value for e in app.error))
        self.approve(app)
        self.save(app)
        self.assertEqual(review.load_review(self.files.review_csv)["f3"]["approved"], "no")

    def test_filter_shows_only_files_not_reviewed(self):
        review.save_review_decision(
            self.files.review_csv, "f1", "pyq", "midsem", "2024", "no"
        )
        app = self.start()
        next(r for r in app.radio if r.label == "Show").set_value("todo").run()
        box = next(b for b in app.selectbox if b.label.startswith("Go to file"))
        self.assertEqual(len(box.options), 2)
        self.assertIn("Scan 2.pdf", self.text(app))


if __name__ == "__main__":
    unittest.main()
