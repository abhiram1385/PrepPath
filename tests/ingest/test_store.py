import tempfile
import unittest
from pathlib import Path

from preppath.ingest import models
from preppath.ingest.store import Store


def remote(drive_id="f1", md5="aaa", modified="2025-01-01T00:00:00Z", name="a.pdf"):
    return models.RemoteFile(
        drive_id=drive_id,
        name=name,
        path=f"Root/{name}",
        mime_type="application/pdf",
        modified_time=modified,
        size=10,
        md5=md5,
    )


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def download(self, drive_id="f1"):
        self.store.mark_downloaded("C1", drive_id, f"raw/C1/{drive_id}.pdf", "hash")

    def test_new_file_is_pending_and_not_current(self):
        document = self.store.upsert_remote("C1", remote())
        self.assertEqual(document.status, models.PENDING)
        self.assertFalse(document.is_current())

    def test_unchanged_file_stays_current(self):
        self.store.upsert_remote("C1", remote())
        self.download()
        self.assertTrue(self.store.upsert_remote("C1", remote()).is_current())

    def test_changed_content_is_not_current(self):
        self.store.upsert_remote("C1", remote())
        self.download()
        self.assertFalse(self.store.upsert_remote("C1", remote(md5="bbb")).is_current())

    def test_rename_without_content_change_stays_current(self):
        self.store.upsert_remote("C1", remote())
        self.download()
        document = self.store.upsert_remote(
            "C1", remote(name="b.pdf", modified="2026-01-01T00:00:00Z")
        )
        self.assertTrue(document.is_current())
        self.assertEqual(document.name, "b.pdf")

    def test_google_document_uses_modified_time(self):
        self.store.upsert_remote("C1", remote(md5=None))
        self.download()
        self.assertTrue(self.store.upsert_remote("C1", remote(md5=None)).is_current())
        newer = remote(md5=None, modified="2026-01-01T00:00:00Z")
        self.assertFalse(self.store.upsert_remote("C1", newer).is_current())

    def test_removed_files_are_kept_and_can_return(self):
        self.store.upsert_remote("C1", remote("f1"))
        self.store.upsert_remote("C1", remote("f2"))
        self.download("f1")
        self.assertEqual(self.store.mark_removed("C1", {"f2"}), 1)
        self.assertEqual(
            self.store.get_document("C1", "f1").status, models.REMOVED
        )
        returned = self.store.upsert_remote("C1", remote("f1"))
        self.assertEqual(returned.status, models.DOWNLOADED)

    def test_courses_are_separate(self):
        self.store.upsert_remote("C1", remote())
        self.store.upsert_remote("C2", remote())
        self.store.mark_removed("C2", set())
        self.assertEqual(self.store.get_document("C1", "f1").status, models.PENDING)

    def test_results_survive_reopening_the_database(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "nested" / "ingest.db"
            analysis = models.Analysis(
                "f1", "hash", True, near_duplicates=[("f2", 0.9)], flags=["x"]
            )
            label = models.Label("f1", "pyq", "midsem", year="2025", confidence=0.9)
            problem = models.Problem("f9", "Root/x", "no_access")
            with Store(path) as store:
                store.upsert_remote("C1", remote())
                store.save_analysis("C1", analysis)
                store.save_label("C1", label)
                store.add_problem("C1", problem)
            with Store(path) as store:
                self.assertEqual(len(store.documents("C1")), 1)
                self.assertEqual(store.analyses("C1"), {"f1": analysis})
                self.assertEqual(store.labels("C1"), {"f1": label})
                self.assertEqual(store.problems("C1"), [problem])
                store.clear_problems("C1")
                self.assertEqual(store.problems("C1"), [])


if __name__ == "__main__":
    unittest.main()
