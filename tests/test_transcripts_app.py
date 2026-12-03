"""The transcripts page, run with Streamlit's test runner on invented files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.index import transcript
from preppath.ingest import models, pipeline, review
from preppath.ingest.store import Store
from tests.index.test_transcript import GOOD
from tests.test_chunks_app import make_pdf

APP = str(config.ROOT / "scripts" / "transcripts_app.py")
TRICK = "See [this link](https://example.com) <b>bold</b> and **stars**"


class SetCheckedTest(unittest.TestCase):
    def test_only_the_checked_line_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "abc.md"
            path.write_text(GOOD.replace("checked: yes", "checked: no"), encoding="utf-8")
            transcript.set_checked(path, True)
            self.assertEqual(path.read_text(encoding="utf-8"), GOOD)
            transcript.set_checked(path, False)
            self.assertFalse(transcript.parse_transcript(path.read_text(encoding="utf-8")).checked)

    def test_a_broken_transcript_is_never_marked(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "abc.md"
            path.write_text("no header", encoding="utf-8")
            with self.assertRaises(transcript.TranscriptError):
                transcript.set_checked(path, True)
            self.assertEqual(path.read_text(encoding="utf-8"), "no header")


class TranscriptsAppTest(unittest.TestCase):
    """f1: approved, with an unchecked transcript of page 2; f2: no transcript;
    f3: a broken transcript."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        courses = self.data / "courses.json"
        courses.write_text(json.dumps({"courses": [{
            "code": "XY101", "name": "X", "drive_folders": ["https://drive.google.com/drive/folders/abc"]}]}),
            encoding="utf-8")
        files = pipeline.CourseFiles("XY101", self.data)
        with Store(files.database) as store:
            for drive_id in ("f1", "f2", "f3"):
                make_pdf(self.data / "raw" / f"{drive_id}.pdf", 2)
                store.upsert_remote("XY101", models.RemoteFile(
                    drive_id, f"{drive_id}.pdf", f"XY101/{drive_id}.pdf", "application/pdf",
                    "2025-01-01T00:00:00Z"))
                store.mark_downloaded("XY101", drive_id, f"raw/{drive_id}.pdf", f"h-{drive_id}")
                store.save_label("XY101", models.Label(drive_id, "solution", "midsem", "2024", 0.8))
                store.save_analysis("XY101", models.Analysis(drive_id, f"h-{drive_id}", True))
            pipeline.write_review(store, "XY101", files)
        review.save_review_decision(files.review_csv, "f1", "solution", "midsem", "2024", "yes")
        typed = self.data / config.TRANSCRIPTS_DIR.name
        typed.mkdir()
        self.f1 = typed / "h-f1.md"
        self.f1.write_text(GOOD.replace("checked: yes", "checked: no").replace("69 mm.", "69 mm. " + TRICK),
                           encoding="utf-8")
        (typed / "h-f3.md").write_text("no header", encoding="utf-8")
        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.data)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.assertEqual(len(app.exception), 0, app.exception)
        return app

    def test_typed_page_next_to_the_original_as_plain_text(self):
        app = self.start()
        box = next(b for b in app.selectbox if b.label.startswith("Transcript"))
        self.assertEqual(len(box.options), 2)  # f1 and the broken f3; f2 has none
        self.assertEqual([s.value for s in app.subheader], ["Page 2"])
        typed = " ".join(t.value for t in app.text)
        self.assertIn("69 mm", typed)
        self.assertIn(TRICK, typed)  # shown as written, never as Markdown
        self.assertEqual(len(app.get("image")), 1)  # the original page 2
        self.assertIn("0 of 2", app.get("progress")[0].proto.text)

    def test_marking_checked_writes_the_file_and_can_be_undone(self):
        app = self.start()
        next(b for b in app.button if b.label.startswith("I compared")).click().run()
        self.assertTrue(transcript.load("h-f1", self.f1.parent).checked)
        self.assertIn("1 of 2", app.get("progress")[0].proto.text)
        next(b for b in app.button if b.label == "Mark as not checked").click().run()
        self.assertFalse(transcript.load("h-f1", self.f1.parent).checked)

    def test_a_broken_transcript_shows_why(self):
        app = self.start()
        next(b for b in app.selectbox if b.label.startswith("Transcript")).select(1).run()
        self.assertIn("cannot be used", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
