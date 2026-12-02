"""The whole of Phase 1 from a pretend Drive to the accuracy figure."""

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from preppath import config
from preppath.ingest import pipeline, review
from preppath.ingest.models import Course, FolderRef
from preppath.ingest.store import Store
from scripts import ingest
from tests.ingest.fake_drive import FakeDrive


def pdf_bytes(sentence: str) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    for line in range(8):
        page.insert_text((50, 72 + 20 * line), f"{sentence} Line {line}.")
    return document.tobytes()


class PipelineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name)
        self.files = pipeline.CourseFiles("XY101", self.data_dir)
        self.course = Course("XY101", "Invented course", (FolderRef("root"),))

        self.drive = FakeDrive()
        self.drive.folder("root", "XY101")
        self.drive.folder("lectures", "Lectures", "root")
        self.drive.folder("mid", "MidSem", "root")
        notes = pdf_bytes("Invented notes about how water moves through soil.")
        self.drive.file("lec", "Lecture 1.pdf", "lectures", content=notes)
        self.drive.file("copy", "Lecture 1 copy.pdf", "root", content=notes)
        paper = pdf_bytes("Invented question about the storage in a reservoir.")
        self.drive.file("paper", "Midsem 2025-26.pdf", "mid", content=paper)
        listed = pdf_bytes("Roll No: 299901 marks obtained: 18 invented sheet.")
        self.drive.file("sheet", "scores.pdf", "mid", content=listed)

        self.store = Store(self.files.database)
        self.addCleanup(self.store.close)

    def run_pipeline(self):
        return pipeline.run(
            self.store, self.course, self.files, self.drive.service()
        )

    def rows(self, path):
        with path.open(encoding="utf-8-sig", newline="") as file:
            return {row["drive_id"]: row for row in csv.DictReader(file)}

    def write_rows(self, path, rows):
        columns = list(next(iter(rows.values())))
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, columns)
            writer.writeheader()
            writer.writerows(rows.values())

    def test_first_run_downloads_checks_and_reports(self):
        result = self.run_pipeline()
        self.assertEqual(result.sync.downloaded, 4)
        self.assertEqual(result.analysis.exact_duplicates, 1)
        self.assertIn("XY101", self.files.report.read_text(encoding="utf-8"))
        self.assertEqual(len(self.rows(self.files.label_sheet)), 3)
        # The hand labels are made blind: no review file exists yet.
        self.assertFalse(self.files.review_csv.exists())
        flags = self.store.analyses("XY101")["sheet"].flags
        self.assertIn("roll_number", flags)
        self.assertIn("graded_answers", flags)

    def test_second_run_skips_unchanged_files(self):
        self.run_pipeline()
        self.drive.requests.clear()
        result = self.run_pipeline()
        self.assertEqual((result.sync.downloaded, result.sync.unchanged), (0, 4))
        self.assertEqual(self.drive.actions("media"), [])

    def test_offline_run_reuses_local_files(self):
        self.run_pipeline()
        self.drive.requests.clear()
        result = pipeline.run(self.store, self.course, self.files)
        self.assertIsNone(result.sync)
        self.assertEqual(result.analysis.analysed, 4)
        self.assertEqual(self.drive.requests, [])

    def test_review_defaults_to_not_approved_and_keeps_the_owners_choice(self):
        self.run_pipeline()
        pipeline.write_review(self.store, "XY101", self.files)
        rows = self.rows(self.files.review_csv)
        self.assertEqual({row["approved"] for row in rows.values()}, {"no"})
        rows["paper"].update(approved="yes", doc_type="solution")
        self.write_rows(self.files.review_csv, rows)

        self.run_pipeline()
        pipeline.write_review(self.store, "XY101", self.files)
        after = self.rows(self.files.review_csv)["paper"]
        self.assertEqual((after["approved"], after["doc_type"]), ("yes", "solution"))
        self.assertEqual(
            list(review.approved_documents(self.files.review_csv)), ["paper"]
        )

    def test_review_is_prefilled_from_the_hand_labels(self):
        self.run_pipeline()
        rows = self.rows(self.files.label_sheet)
        rows["paper"].update(doc_type="solution", exam_type="endsem", year="2024")
        self.write_rows(self.files.label_sheet, rows)
        self.assertEqual(pipeline.write_review(self.store, "XY101", self.files), 1)
        paper = self.rows(self.files.review_csv)["paper"]
        labels = (paper["doc_type"], paper["exam_type"], paper["year"])
        self.assertEqual(labels, ("solution", "endsem", "2024"))
        self.assertEqual(paper["approved"], "no")

    def test_changed_file_loses_its_approval(self):
        self.run_pipeline()
        pipeline.write_review(self.store, "XY101", self.files)
        rows = self.rows(self.files.review_csv)
        rows["paper"]["approved"] = "yes"
        self.write_rows(self.files.review_csv, rows)

        new = pdf_bytes("A different invented question about evaporation.")
        self.drive.file("paper", "Midsem 2025-26.pdf", content=new)
        self.run_pipeline()
        pipeline.write_review(self.store, "XY101", self.files)
        self.assertEqual(review.approved_documents(self.files.review_csv), {})

    def test_accuracy_uses_the_hand_labels(self):
        self.run_pipeline()
        rows = self.rows(self.files.label_sheet)
        rows["paper"].update(doc_type="pyq", exam_type="midsem", year="2025")
        self.write_rows(self.files.label_sheet, rows)
        result = pipeline.measure_accuracy(self.store, "XY101", self.files)
        self.assertEqual(result.labelled, 1)
        self.assertEqual(result.fields["doc_type"].accuracy, 1.0)
        self.assertTrue(self.files.accuracy_report.exists())


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.courses = Path(folder.name) / "courses.json"
        self.courses.write_text(
            json.dumps(
                {
                    "courses": [
                        {
                            "code": "XY101",
                            "name": "Invented",
                            "drive_folders": [
                                "https://drive.google.com/drive/folders/abc"
                            ],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )

    def call(self, *argv):
        errors = io.StringIO()
        with mock.patch.object(config, "COURSES_FILE", self.courses):
            with contextlib.redirect_stderr(errors):
                return ingest.main(list(argv)), errors.getvalue()

    def test_unknown_course_is_explained(self):
        code, message = self.call("run", "--course", "NOPE")
        self.assertEqual(code, 1)
        self.assertIn("XY101", message)

    def test_missing_course_file_is_explained(self):
        self.courses.unlink()
        code, message = self.call("run", "--course", "XY101")
        self.assertEqual(code, 1)
        self.assertIn("courses.json", message)

    def test_missing_drive_setting_is_explained(self):
        data = self.courses.parent
        files = pipeline.CourseFiles("XY101", data)
        with (
            mock.patch.object(pipeline, "CourseFiles", return_value=files),
            mock.patch.object(config, "load_env"),
            mock.patch.dict("os.environ", {"GOOGLE_OAUTH_CLIENT_FILE": ""}),
        ):
            code, message = self.call("run", "--course", "XY101")
        self.assertEqual(code, 1)
        self.assertIn("GOOGLE_OAUTH_CLIENT_FILE", message)


if __name__ == "__main__":
    unittest.main()
