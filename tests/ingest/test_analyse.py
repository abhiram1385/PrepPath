"""All file contents, names and roll numbers here are invented."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from preppath.ingest import models
from preppath.ingest.analyse import AnalysisSummary, analyse_course
from preppath.ingest.store import Store

COURSE = "XX101"


def words(start, end):
    return " ".join(f"word{number}" for number in range(start, end))


LONG_TEXT = words(0, 200)
EDITED_TEXT = words(0, 190)  # shares most of LONG_TEXT
OTHER_TEXT = words(1000, 1200)


class AnalyseCourseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name) / "data"
        self.cache = self.data / "text"
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def add(self, drive_id, name, content, download=True):
        """Record a file and, unless told not to, save its local copy."""
        remote = models.RemoteFile(
            drive_id, name, f"Root/{name}", "text/plain", "2025-01-01T00:00:00Z"
        )
        self.store.upsert_remote(COURSE, remote)
        if not download:
            return None
        local = f"raw/{COURSE}/{drive_id}{Path(name).suffix}"
        path = self.data / local
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode())
        digest = hashlib.sha256(content.encode()).hexdigest()
        self.store.mark_downloaded(COURSE, drive_id, local, digest)
        return path

    def run_analysis(self):
        summary = analyse_course(self.store, COURSE, self.data, self.cache)
        return summary, self.store.analyses(COURSE)

    def test_summary_and_saved_results(self):
        self.add("a", "notes.txt", LONG_TEXT)
        self.add("b", "notes copy.txt", LONG_TEXT)
        self.add("c", "notes v2.txt", EDITED_TEXT)
        self.add("d", "list.txt", "Roll No: 299901")
        self.add("e", "bundle.zip", "not really an archive")
        self.add("f", "photo.jpg", "not really a picture")
        self.add("g", "later.txt", "", download=False)
        summary, results = self.run_analysis()
        self.assertEqual(
            summary,
            AnalysisSummary(
                analysed=6,
                unreadable=1,
                scans=1,
                exact_duplicates=1,
                near_duplicate_pairs=1,
                flagged=3,
            ),
        )
        self.assertEqual(sorted(results), ["a", "b", "c", "d", "e", "f"])
        self.assertEqual(results["b"].duplicate_of, "a")
        self.assertIsNone(results["a"].duplicate_of)
        # The redundant copy "b" takes no part in the text comparison.
        self.assertEqual([i for i, _ in results["a"].near_duplicates], ["c"])
        self.assertEqual([i for i, _ in results["c"].near_duplicates], ["a"])
        self.assertEqual(results["b"].near_duplicates, [])
        self.assertEqual(results["d"].flags, [models.FLAG_ROLL_NUMBER])
        self.assertEqual(results["e"].flags, [models.FLAG_ARCHIVE])
        self.assertEqual(results["f"].flags, [models.FLAG_UNCHECKED_SCAN])
        self.assertTrue(results["f"].is_scan)
        self.assertEqual(results["a"].flags, [])

    def test_saved_results_hold_codes_not_the_matched_data(self):
        self.add("a", "sheet.txt", "Name: Zed Example\nRoll No: 299901")
        _, results = self.run_analysis()
        saved = repr(results["a"])
        self.assertNotIn("Zed", saved)
        self.assertNotIn("299901", saved)

    def test_identical_copies_share_personal_flags(self):
        self.add("a", "work.txt", OTHER_TEXT)
        self.add("b", "299901_Zed_Example.txt", OTHER_TEXT)
        _, results = self.run_analysis()
        self.assertEqual(results["b"].duplicate_of, "a")
        self.assertEqual(results["a"].flags, [models.FLAG_ROLL_NUMBER])

    def test_missing_file_is_unreadable_even_if_its_text_is_cached(self):
        path = self.add("a", "notes.txt", LONG_TEXT)
        self.add("b", "notes copy.txt", LONG_TEXT)
        self.run_analysis()
        path.unlink()  # "a" was the copy that was kept
        summary, results = self.run_analysis()
        self.assertEqual(summary.unreadable, 1)
        self.assertEqual(summary.exact_duplicates, 0)
        self.assertFalse(results["a"].readable)
        self.assertEqual(results["a"].error, "local file missing")
        self.assertEqual(results["a"].flags, [models.FLAG_UNREADABLE])
        self.assertTrue(results["b"].readable)
        self.assertIsNone(results["b"].duplicate_of)

    def test_broken_file_does_not_stop_the_run(self):
        self.add("a", "broken.pdf", "this is not a pdf")
        self.add("b", "notes.txt", LONG_TEXT)
        summary, results = self.run_analysis()
        self.assertEqual((summary.analysed, summary.unreadable), (2, 1))
        self.assertTrue(results["a"].error)

    def test_second_run_gives_the_same_result(self):
        self.add("a", "notes.txt", LONG_TEXT)
        self.add("b", "notes copy.txt", LONG_TEXT)
        self.add("c", "notes v2.txt", EDITED_TEXT)
        self.assertEqual(self.run_analysis(), self.run_analysis())

    def test_stale_values_are_replaced(self):
        self.add("a", "notes.txt", LONG_TEXT)
        self.add("b", "notes copy.txt", LONG_TEXT)
        self.add("c", "299901.txt", EDITED_TEXT)
        self.run_analysis()
        # New content for "b" and "c" arrives, and "c" is renamed.
        self.add("b", "notes copy.txt", OTHER_TEXT)
        self.add("c", "fresh.txt", words(2000, 2200))
        summary, results = self.run_analysis()
        self.assertEqual(
            summary,
            AnalysisSummary(3, 0, 0, 0, 0, 0),
        )
        self.assertIsNone(results["b"].duplicate_of)
        self.assertEqual(results["a"].near_duplicates, [])
        self.assertEqual(results["c"].flags, [])

    def test_empty_course(self):
        summary, results = self.run_analysis()
        self.assertEqual(summary, AnalysisSummary(0, 0, 0, 0, 0, 0))
        self.assertEqual(results, {})


if __name__ == "__main__":
    unittest.main()
