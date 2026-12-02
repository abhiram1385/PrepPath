import unittest

from preppath.ingest import models
from preppath.ingest.report import build_report
from preppath.ingest.store import Store


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def add(
        self,
        drive_id,
        doc_type="pyq",
        exam="midsem",
        year="2025",
        sha=None,
        analysis=None,
        name=None,
    ):
        name = name or f"{drive_id}.pdf"
        remote = models.RemoteFile(
            drive_id, name, f"Course/{name}", "application/pdf", "2025-01-01T00:00:00Z"
        )
        self.store.upsert_remote("C1", remote)
        sha = sha or f"h{drive_id}"
        self.store.mark_downloaded("C1", drive_id, f"raw/{drive_id}", sha)
        self.store.save_label("C1", models.Label(drive_id, doc_type, exam, year, 0.8))
        values = {"readable": True, **(analysis or {})}
        self.store.save_analysis("C1", models.Analysis(drive_id, sha, **values))

    def report(self):
        return build_report(self.store, "C1")

    def test_empty_course(self):
        text = self.report()
        self.assertIn("Downloaded files: 0", text)
        self.assertIn("No downloaded files", text)
        self.assertIn("rules", text)

    def test_types_and_status_count_only_downloads_as_present(self):
        self.add("f1")
        self.add("f2")
        self.add("f3", doc_type="lab", exam="none")
        self.store.mark_removed("C1", {"f1"})
        pending = models.RemoteFile(
            "f4", "new.pdf", "Course/new.pdf", "application/pdf", "t"
        )
        self.store.upsert_remote("C1", pending)
        text = self.report()
        self.assertIn("Downloaded files: 1 (1 with distinct content)", text)
        # type, downloaded, distinct, pending, failed, removed
        self.assertIn("| pyq | 1 | 1 | 0 | 0 | 1 |", text)
        self.assertIn("| lab | 0 | 0 | 0 | 0 | 1 |", text)
        self.assertIn("| not classified | 0 | 0 | 1 | 0 | 0 |", text)
        self.assertNotIn("| midsem | 2025 | 2 |", text)
        self.assertIn("Incomplete data", text)

    def test_few_years_and_only_solutions(self):
        self.add("f1", doc_type="solution", year="2025")
        self.add("f2", doc_type="solution", exam="endsem", year="2024")
        self.add("f3", doc_type="solution", exam="none")
        text = self.report()
        self.assertIn("| endsem | 2024 | 0 | 1 |", text)
        self.assertIn("| midsem | 2025 | 0 | 1 |", text)
        self.assertIn("Topic weights and mock papers: weak", text)
        self.assertIn("2 known year(s) (2024, 2025)", text)
        self.assertIn("No unsolved question papers", text)
        self.assertIn("1 for coursework", text)
        self.assertIn("Lessons: weak", text)
        self.assertIn("Practice questions: weak", text)
        self.assertIn("No course handout", text)

    def test_enough_years_and_material(self):
        for year in ("2022", "2023", "2024"):
            self.add(f"p{year}", year=year)
        self.add("s", doc_type="solution", exam="endsem", year="2024")
        self.add("n", doc_type="lecture_notes", exam="none")
        self.add("t", doc_type="tutorial", exam="none")
        self.add("h", doc_type="handout", exam="none")
        text = self.report()
        self.assertIn("mock papers: enough years to start", text)
        self.assertIn("Only solutions, no question paper, for: endsem 2024", text)
        self.assertNotIn("Lessons: weak", text)
        self.assertNotIn("No unsolved question papers", text)

    def test_no_papers(self):
        self.add("n", doc_type="lecture_notes", exam="none")
        self.assertIn("Topic weights and mock papers: not possible", self.report())

    def test_unknown_years_do_not_count(self):
        self.add("f1", year="")
        text = self.report()
        self.assertIn("0 known year(s)", text)
        self.assertIn("1 paper or solution file(s) have no year", text)

    def test_duplicates_scans_unreadable_and_flags(self):
        self.add("f1", sha="same", analysis={"near_duplicates": [("f3", 0.9)]})
        self.add("f2", sha="same", analysis={"duplicate_of": "f1"})
        self.add(
            "f3",
            analysis={
                "near_duplicates": [("f1", 0.9)],
                "is_scan": True,
                "flags": [models.FLAG_UNCHECKED_SCAN, models.FLAG_ROLL_NUMBER],
            },
        )
        self.add(
            "f4",
            analysis={
                "readable": False,
                "error": "password protected",
                "flags": [models.FLAG_UNREADABLE],
            },
        )
        text = self.report()
        self.assertIn("4 (3 with distinct content)", text)
        self.assertIn("## Exact duplicates (1 group(s))", text)
        self.assertIn("`Course/f1.pdf`, `Course/f2.pdf`", text)
        self.assertIn("## Near duplicates (1 pair(s))", text)
        self.assertIn("similarity 0.90", text)
        self.assertIn("## Scans (1)", text)
        self.assertIn("Scans need OCR", text)
        self.assertIn("## Unreadable files (1)", text)
        self.assertIn("password protected", text)
        self.assertIn("at least one privacy flag: 1 of 4 checked", text)
        self.assertIn("| roll_number | 1 |", text)
        self.assertNotIn("| unreadable |", text)

    def test_unchecked_files_are_admitted(self):
        self.add("f1")
        self.store.save_analysis("C1", models.Analysis("f1", "older", True))
        text = self.report()
        self.assertIn("no current content check", text)
        self.assertIn("have not been checked for scans", text)

    def test_problems_are_listed(self):
        self.store.add_problem(
            "C1", models.Problem("x", "Course/locked", "no_access", "HTTP 403")
        )
        text = self.report()
        self.assertIn("| no_access | 1 |", text)
        self.assertIn("`Course/locked`: no_access `HTTP 403`", text)

    def test_file_names_cannot_break_the_markdown(self):
        self.add("f1", name="a|b`c\nd.pdf", analysis={"is_scan": True})
        self.assertIn("- `Course/a\\|b'c d.pdf`", self.report())


if __name__ == "__main__":
    unittest.main()
