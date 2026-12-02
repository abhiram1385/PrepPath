import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from google.auth.exceptions import RefreshError

from preppath import config
from preppath.ingest import models
from preppath.ingest.crawler import crawl
from preppath.ingest.downloader import sync
from preppath.ingest.models import CrawlResult, FolderRef, Problem, RemoteFile
from preppath.ingest.store import Store
from tests.ingest import fake_drive as fake
from tests.ingest.fake_drive import FakeDrive


def sha256(content):
    return hashlib.sha256(content).hexdigest()


class DownloaderTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("time.sleep")  # retries must not slow the tests down
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name) / "data"
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.drive = FakeDrive(page_size=100)
        self.drive.folder("root", "Course")

    def sync(self, result=None):
        service = self.drive.service()
        if result is None:
            result = crawl(service, [FolderRef("root")])
        return sync(service, self.store, "C1", result, self.data_dir)

    def document(self, drive_id):
        return self.store.get_document("C1", drive_id)

    def local(self, drive_id):
        return self.data_dir / self.document(drive_id).local_path

    def stored_files(self):
        """Every file on disk, relative to the data folder."""
        return sorted(
            p.relative_to(self.data_dir).as_posix()
            for p in self.data_dir.rglob("*")
            if p.is_file()
        )

    def counts(self, summary):
        return (summary.downloaded, summary.unchanged, summary.failed, summary.removed)

    def reasons(self, summary):
        return sorted((p.drive_id, p.reason) for p in summary.problems)

    # Normal downloads

    def test_downloads_binary_files(self):
        self.drive.file("f1", "Notes.PDF", "root", content=b"invented notes")
        summary = self.sync()
        self.assertEqual(self.counts(summary), (1, 0, 0, 0))
        self.assertEqual(summary.problems, [])
        document = self.document("f1")
        self.assertEqual(document.status, models.DOWNLOADED)
        self.assertEqual(document.local_path, "raw/C1/f1.pdf")
        self.assertEqual(document.sha256, sha256(b"invented notes"))
        self.assertEqual(self.local("f1").read_bytes(), b"invented notes")
        self.assertEqual(self.stored_files(), ["raw/C1/f1.pdf"])
        query = next(q for kind, _, q, _ in self.drive.requests if kind == "media")
        self.assertEqual(query, {"alt": "media", "supportsAllDrives": "true"})

    def test_exports_google_documents_and_slides(self):
        self.drive.google_file("doc", "Notes v1.2", "root", exported=b"doc pdf")
        self.drive.google_file(
            "deck", "Week 1", "root", fake.GOOGLE_SLIDES, exported=b"deck pdf"
        )
        self.assertEqual(self.counts(self.sync()), (2, 0, 0, 0))
        self.assertEqual(self.stored_files(), ["raw/C1/deck.pdf", "raw/C1/doc.pdf"])
        self.assertEqual(self.document("doc").sha256, sha256(b"doc pdf"))
        self.assertEqual(self.drive.actions("media"), [])
        queries = [q for kind, _, q, _ in self.drive.requests if kind == "export"]
        self.assertEqual(
            [q["mimeType"] for q in queries], ["application/pdf"] * 2
        )

    def test_large_file_arrives_in_several_chunks(self):
        content = bytes(range(256)) * 4
        self.drive.file("big", "big.pdf", "root", content=content)
        with mock.patch.object(config, "DRIVE_CHUNK_BYTES", 100):
            self.sync()
        self.assertEqual(self.local("big").read_bytes(), content)
        self.assertEqual(len(self.drive.actions("media")), 11)

    def test_empty_file(self):
        self.drive.file("empty", "empty.txt", "root", content=b"")
        self.assertEqual(self.counts(self.sync()), (1, 0, 0, 0))
        self.assertEqual(self.local("empty").read_bytes(), b"")

    def test_suffix_comes_from_the_name_only_if_it_is_plain(self):
        names = {
            "a": ("archive.tar.GZ", ".gz"),
            "b": ("no extension", ""),
            "c": ("odd.p d f", ""),
            "d": ("long.abcdefghij", ""),
            "e": ("trick.\\..\\x", ""),
            "f": ("trailing dot.", ""),
        }
        for drive_id, (name, _) in names.items():
            self.drive.file(
                drive_id, name, "root", mime_type="application/octet-stream"
            )
        self.sync()
        for drive_id, (name, suffix) in names.items():
            with self.subTest(name=name):
                self.assertEqual(
                    self.document(drive_id).local_path, f"raw/C1/{drive_id}{suffix}"
                )

    def test_known_mime_type_decides_the_suffix(self):
        self.drive.file("a", "Lecture 3. Runoff", "root")
        self.drive.file("b", "photo", "root", mime_type="image/jpeg")
        self.sync()
        self.assertEqual(self.document("a").local_path, "raw/C1/a.pdf")
        self.assertEqual(self.document("b").local_path, "raw/C1/b.jpg")

    def test_resource_key_is_sent_with_the_download(self):
        self.drive.file("f", "f.pdf", "root", resourceKey="k1")
        self.sync()
        headers = next(h for kind, _, _, h in self.drive.requests if kind == "media")
        self.assertEqual(headers["X-Goog-Drive-Resource-Keys"], "f/k1")

    # Incremental runs

    def test_second_run_downloads_nothing(self):
        self.drive.file("f", "f.pdf", "root")
        self.drive.google_file("doc", "Doc", "root")
        self.sync()
        self.drive.requests.clear()
        self.assertEqual(self.counts(self.sync()), (0, 2, 0, 0))
        self.assertEqual(self.drive.actions("media"), [])
        self.assertEqual(self.drive.actions("export"), [])

    def test_changed_files_are_downloaded_again(self):
        self.drive.file("f", "f.pdf", "root", content=b"first")
        self.drive.google_file("doc", "Doc", "root", exported=b"first export")
        self.sync()
        self.drive.file("f", "f.pdf", content=b"second")
        self.drive.contents["doc"] = b"second export"
        self.drive.items["doc"]["modifiedTime"] = "2026-02-02T00:00:00.000Z"
        self.assertEqual(self.counts(self.sync()), (2, 0, 0, 0))
        self.assertEqual(self.local("f").read_bytes(), b"second")
        self.assertEqual(self.local("doc").read_bytes(), b"second export")

    def test_missing_local_file_is_downloaded_again(self):
        self.drive.file("f", "f.pdf", "root")
        self.sync()
        self.local("f").unlink()
        self.assertEqual(self.counts(self.sync()), (1, 0, 0, 0))
        self.assertTrue(self.local("f").is_file())

    # Failures

    def test_one_failure_does_not_stop_the_others(self):
        for drive_id in ("a", "b", "c", "d", "e"):
            self.drive.file(drive_id, f"{drive_id}.pdf", "root")
        self.drive.google_file("huge", "Huge", "root")
        self.drive.fail("media", "a", 404, "notFound")
        self.drive.fail("media", "b", 403, "cannotDownloadFile")
        self.drive.fail("media", "c", error=ConnectionResetError())
        self.drive.fail("media", "d", 403, "downloadQuotaExceeded")
        self.drive.fail("export", "huge", 403, "exportSizeLimitExceeded")
        summary = self.sync()
        self.assertEqual(self.counts(summary), (1, 0, 5, 0))
        self.assertEqual(
            self.reasons(summary),
            [
                ("a", "not_found"),
                ("b", "no_access"),
                ("c", "download_failed"),
                ("d", "rate_limited"),
                ("huge", "export_too_large"),
            ],
        )
        self.assertCountEqual(self.store.problems("C1"), summary.problems)
        self.assertEqual(self.document("a").status, models.FAILED)
        self.assertEqual(self.document("e").status, models.DOWNLOADED)
        self.assertEqual(self.stored_files(), ["raw/C1/e.pdf"])

    def test_failure_halfway_leaves_no_partial_file(self):
        self.drive.file("f", "f.pdf", "root", content=b"x" * 30)
        self.drive.fail("media", "f", 500, "backendError", after=1)
        with mock.patch.object(config, "DRIVE_CHUNK_BYTES", 10):
            summary = self.sync()
        self.assertEqual(self.counts(summary), (0, 0, 1, 0))
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(self.sleep.call_count, config.DRIVE_RETRIES)

    def test_temporary_errors_are_retried(self):
        self.drive.file("f", "f.pdf", "root")
        self.drive.fail("media", "f", 403, "rateLimitExceeded", times=2)
        self.assertEqual(self.counts(self.sync()), (1, 0, 0, 0))
        self.assertEqual(self.sleep.call_count, 2)

    def test_interruption_removes_the_partial_file(self):
        self.drive.file("f", "f.pdf", "root", content=b"x" * 30)
        self.drive.fail("media", "f", after=1, error=KeyboardInterrupt())
        with mock.patch.object(config, "DRIVE_CHUNK_BYTES", 10):
            with self.assertRaises(KeyboardInterrupt):
                self.sync()
        self.assertEqual(self.stored_files(), [])
        self.assertEqual(self.document("f").status, models.PENDING)

    def test_wrong_checksum_keeps_the_older_copy(self):
        self.drive.file("f", "f.pdf", "root", content=b"good")
        self.sync()
        self.drive.items["f"]["md5Checksum"] = hashlib.md5(b"newer").hexdigest()
        self.drive.contents["f"] = b"garbled"
        summary = self.sync()
        self.assertEqual(self.reasons(summary), [("f", "checksum_mismatch")])
        self.assertEqual(self.document("f").status, models.FAILED)
        self.assertEqual(self.local("f").read_bytes(), b"good")
        self.assertEqual(self.stored_files(), ["raw/C1/f.pdf"])
        # Once Drive and the content agree, the file is fetched again.
        self.drive.contents["f"] = b"newer"
        self.assertEqual(self.counts(self.sync()), (1, 0, 0, 0))

    def test_failed_rename_removes_the_partial_file(self):
        self.drive.file("f", "f.pdf", "root")
        with mock.patch("os.replace", side_effect=PermissionError(13, "in use")):
            summary = self.sync()
        self.assertEqual(self.reasons(summary), [("f", "download_failed")])
        self.assertEqual(self.stored_files(), [])

    def test_too_large_file_is_not_requested(self):
        self.drive.file("f", "f.pdf", "root", content=b"12345678901")
        with mock.patch.object(config, "DRIVE_MAX_FILE_BYTES", 10):
            summary = self.sync()
        self.assertEqual(self.counts(summary), (0, 0, 1, 0))
        self.assertEqual(self.reasons(summary), [("f", "too_large")])
        self.assertEqual(self.drive.actions("media"), [])

    def test_ids_that_could_escape_the_folder_are_rejected(self):
        bad_ids = ["../escape", "..\\escape", "C:escape", "a/b", "..", ""]
        files = [
            RemoteFile(i, "x.pdf", "Course/x.pdf", fake.PDF, "2025-01-01T00:00:00Z")
            for i in bad_ids
        ]
        summary = self.sync(CrawlResult(files=files))
        self.assertEqual(self.counts(summary), (0, 0, len(bad_ids), 0))
        self.assertEqual({p.reason for p in summary.problems}, {"unsafe_id"})
        self.assertEqual(self.drive.requests, [])
        self.assertEqual(list(self.data_dir.parent.rglob("*escape*")), [])

    def test_unsafe_course_code_is_refused(self):
        with self.assertRaises(ValueError):
            sync(
                self.drive.service(),
                self.store,
                "../C1",
                CrawlResult(),
                self.data_dir,
            )

    def test_failed_sign_in_stops_the_run(self):
        self.drive.file("f", "f.pdf", "root")
        self.drive.fail("media", "f", error=RefreshError("invalid_grant"))
        with self.assertRaises(RefreshError):
            self.sync()
        self.assertEqual(self.stored_files(), [])

    # Problems and removals

    def test_only_the_latest_problems_are_kept(self):
        self.store.add_problem("C1", Problem("old", "Course/old", "no_access"))
        self.store.add_problem("C2", Problem("other", "Else/x", "no_access"))
        problem = Problem("s", "Course/s", "broken_shortcut", "no target")
        summary = self.sync(CrawlResult(problems=[problem]))
        self.assertEqual(summary.problems, [problem])
        self.assertEqual(self.store.problems("C1"), [problem])
        self.assertEqual(len(self.store.problems("C2")), 1)
        self.assertEqual(summary.failed, 0)

    def test_files_gone_from_drive_are_marked_but_kept(self):
        self.drive.file("stay", "stay.pdf", "root")
        self.drive.file("gone", "gone.pdf", "root")
        self.sync()
        self.drive.items["gone"]["trashed"] = True
        self.assertEqual(self.counts(self.sync()), (0, 1, 0, 1))
        self.assertEqual(self.document("gone").status, models.REMOVED)
        self.assertTrue(self.local("gone").is_file())
        self.assertEqual(self.counts(self.sync()), (0, 1, 0, 0))
        # Restored in Drive: the kept copy is still current.
        self.drive.items["gone"]["trashed"] = False
        self.assertEqual(self.counts(self.sync()), (0, 2, 0, 0))
        self.assertEqual(self.document("gone").status, models.DOWNLOADED)

    def test_incomplete_crawl_removes_nothing(self):
        self.drive.folder("sub", "Sub", "root")
        self.drive.file("f", "f.pdf", "sub")
        self.sync()
        self.drive.fail("list", "sub", 403, "insufficientFilePermissions")
        summary = self.sync()
        self.assertEqual(self.counts(summary), (0, 0, 0, 0))
        self.assertEqual(self.document("f").status, models.DOWNLOADED)

    def test_file_that_became_restricted_is_not_removed(self):
        self.drive.file("f", "f.pdf", "root")
        self.sync()
        self.drive.items["f"]["capabilities"] = {"canDownload": False}
        summary = self.sync()
        self.assertEqual(summary.removed, 0)
        self.assertEqual(self.reasons(summary), [("f", "download_restricted")])
        self.assertEqual(self.document("f").status, models.DOWNLOADED)


if __name__ == "__main__":
    unittest.main()
