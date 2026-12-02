import csv
import tempfile
import unittest
from pathlib import Path

from preppath.ingest import accuracy, models, review
from preppath.ingest.store import Store


class AccuracyTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "labels.csv"
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def add(self, drive_id, doc_type="pyq", exam="midsem", year="2025", predict=True):
        remote = models.RemoteFile(
            drive_id,
            f"{drive_id}.pdf",
            f"Course/{drive_id}.pdf",
            "application/pdf",
            "2025-01-01T00:00:00Z",
        )
        self.store.upsert_remote("C1", remote)
        self.store.mark_downloaded("C1", drive_id, f"raw/{drive_id}", f"h{drive_id}")
        if predict:
            label = models.Label(drive_id, doc_type, exam, year, 0.8, reason="why")
            self.store.save_label("C1", label)

    def fill(self, labels):
        """Write the sheet, then type (doc_type, exam_type, year) into it."""
        review.write_label_sheet(self.store, "C1", self.path)
        with open(self.path, encoding="utf-8-sig", newline="") as file:
            rows = list(csv.DictReader(file))
        for row in rows:
            if row["drive_id"] in labels:
                row.update(zip(review.LABEL_FIELDS, labels[row["drive_id"]]))
        with open(self.path, "w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, review.SHEET_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)

    def score(self):
        return accuracy.score(self.store, "C1", self.path)

    def test_no_labels_means_no_figure(self):
        self.add("f1")
        self.fill({})
        report = self.score()
        self.assertEqual(report.labelled, 0)
        self.assertIsNone(report.fields["doc_type"].accuracy)
        text = accuracy.format_report(report)
        self.assertIn("no accuracy figure", text)
        self.assertNotIn("%", text)

    def test_counts_each_field_only_where_filled(self):
        self.add("f1")
        self.add("f2", doc_type="lab", exam="none", year="")
        self.add("f3")
        self.fill(
            {
                "f1": ("pyq", "endsem", ""),
                "f2": ("lab", "", "unknown"),
            }
        )
        report = self.score()
        counts = {n: (s.correct, s.total) for n, s in report.fields.items()}
        self.assertEqual(
            counts, {"doc_type": (2, 2), "exam_type": (0, 1), "year": (1, 1)}
        )
        self.assertEqual(len(report.mistakes), 1)
        mistake = report.mistakes[0]
        self.assertEqual(
            (mistake.drive_id, mistake.field, mistake.expected, mistake.predicted),
            ("f1", "exam_type", "endsem", "midsem"),
        )
        self.assertEqual((report.labelled, report.target), (2, 3))
        text = accuracy.format_report(report)
        self.assertIn("Fewer than the target were labelled (2 of 3)", text)
        self.assertIn("| doc_type | 2 | 2 | 100.0% |", text)
        self.assertIn("| exam_type | 0 | 1 | 0.0% |", text)
        self.assertIn("Course/f1.pdf", text)

    def test_unlabelled_field_has_no_percentage(self):
        self.add("f1")
        self.fill({"f1": ("pyq", "", "")})
        text = accuracy.format_report(self.score())
        self.assertIn("| year | 0 | 0 | not labelled |", text)
        self.assertNotIn("Fewer than the target", text)

    def test_compares_with_saved_rules_labels(self):
        self.add("f1")
        self.fill({"f1": ("lab", "", "")})
        self.store.save_label("C1", models.Label("f1", "lab", "none"))
        self.assertEqual(self.score().fields["doc_type"].correct, 1)

    def test_missing_and_unpredicted_files_are_reported_not_counted(self):
        self.add("f1")
        self.add("f2", predict=False)
        self.add("f3")
        self.store.save_label("C1", models.Label("f3", "pyq", "none", source="llm"))
        self.fill({i: ("pyq", "", "") for i in ("f1", "f2", "f3")})
        self.store.mark_removed("C1", {"f2", "f3"})
        report = self.score()
        self.assertEqual(
            (report.labelled, report.skipped_missing, report.skipped_unpredicted),
            (0, 1, 2),
        )
        self.assertIn("not downloaded now: 1", accuracy.format_report(report))

    def test_missing_sheet_is_an_error(self):
        with self.assertRaises(review.ReviewFileError):
            self.score()


if __name__ == "__main__":
    unittest.main()
