import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qdrant_client import QdrantClient

from preppath import config
from preppath.chat.search import RERANKED, Searcher
from preppath.index import upload, vector_index
from scripts import upload_index
from tests.chat.fakes import COLLECTION, COURSE, FakeReranker, make_chunks, make_index


def row(path, drive_id, approved="yes", doc_type="slides", scan="no", flags=""):
    return drive_id, {"path": path, "approved": approved, "doc_type": doc_type,
                      "scan": scan, "flags": flags}


REVIEW = dict([
    row("XY101/infiltration.pdf", "drive-infiltration"),
    row("XY101/groundwater.pdf", "drive-groundwater"),
    row("XY101/evaporation.pdf", "drive-evaporation", scan="yes", flags="unchecked_scan"),
    row("XY101/handout.pdf", "drive-handout", flags="email_address"),
    row("XY101/book.pdf", "drive-book", doc_type="book"),
    row("XY101/rejected.pdf", "drive-rejected", approved="no"),
])


class SelectTest(unittest.TestCase):
    def test_defaults_leave_out_books_scans_and_privacy_flags(self):
        selection = upload.select_files(REVIEW)
        self.assertEqual(set(selection.allowed), {"drive-infiltration", "drive-groundwater"})
        self.assertEqual(dict(selection.excluded), {
            "XY101/book.pdf": "book",
            "XY101/evaporation.pdf": "scanned or handwritten",
            "XY101/handout.pdf": "privacy flag: email_address",
        })

    def test_owner_can_include_scans_and_flagged_files_but_never_books(self):
        selection = upload.select_files(REVIEW, include_scans=True, include_flagged=True)
        self.assertEqual(set(selection.allowed), {"drive-infiltration", "drive-groundwater",
                                                   "drive-evaporation", "drive-handout"})
        self.assertEqual(selection.excluded, [("XY101/book.pdf", "book")])


class UploadTest(unittest.TestCase):
    def setUp(self):
        self.local, self.embedder = make_index()
        self.cloud = QdrantClient(":memory:")
        for client in (self.local, self.cloud):
            self.addCleanup(client.close)
        patcher = mock.patch.object(config, "EMBEDDING_SIZE", self.embedder.dense_size)
        patcher.start()
        self.addCleanup(patcher.stop)

    def upload(self, allowed):
        return upload.upload_course(self.local, self.cloud, COLLECTION, COURSE, allowed)

    def test_only_allowed_files_are_copied_and_search_works_on_the_copy(self):
        result = self.upload({"drive-groundwater", "drive-infiltration"})
        self.assertEqual((result.uploaded, result.removed, result.files), (4, 0, 2))
        searcher = Searcher(self.cloud, COLLECTION, self.embedder, FakeReranker())
        found = searcher.search("Darcy's law hydraulic conductivity gradient", COURSE, RERANKED)
        self.assertEqual((found[0].path, found[0].page), ("XY101/groundwater.pdf", 2))
        self.assertNotIn("XY101/evaporation.pdf", {p.path for p in found})

    def test_the_index_lists_its_courses(self):
        self.assertEqual(vector_index.course_codes(self.local, COLLECTION), {COURSE})
        self.assertEqual(vector_index.course_codes(self.cloud, COLLECTION), set())
        self.upload({"drive-groundwater"})
        self.assertEqual(vector_index.course_codes(self.cloud, COLLECTION), {COURSE})

    def test_a_second_upload_removes_what_is_no_longer_allowed(self):
        self.upload({"drive-groundwater", "drive-infiltration"})
        result = self.upload({"drive-groundwater"})
        self.assertEqual((result.uploaded, result.removed), (2, 2))
        ids = set(vector_index.point_ids(self.cloud, COLLECTION, COURSE))
        wanted = {c.chunk_id for c in make_chunks() if c.drive_id == "drive-groundwater"}
        self.assertEqual(ids, wanted)


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        courses = data / "courses.json"
        courses.write_text(json.dumps({"courses": [{"code": COURSE, "name": "X",
            "drive_folders": ["https://drive.google.com/drive/folders/abc"]}]}), encoding="utf-8")
        (data / config.REVIEW_DIR.name).mkdir()
        (data / config.REVIEW_DIR.name / f"{COURSE}.csv").write_text("stand-in", encoding="utf-8")
        for target, name, value in ((config, "COURSES_FILE", courses), (config, "DATA_DIR", data),
                                    (upload_index, "load_review", lambda path: REVIEW)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.report = data / "reports" / f"{COURSE}_cloud_upload.md"

    def run_command(self, *args, **clients):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = upload_index.main(["run", "--course", COURSE, *args], **clients)
        return code, out.getvalue()

    def test_without_confirmation_nothing_is_uploaded(self):
        cloud = mock.Mock()
        code, out = self.run_command(cloud=cloud, local=mock.Mock())
        self.assertEqual(code, 0)
        self.assertIn("Dry run", out)
        self.assertIn("left out: XY101/evaporation.pdf (scanned or handwritten)", out)
        cloud.assert_not_called()
        self.assertEqual(cloud.method_calls, [])
        self.assertIn("Dry run: nothing was uploaded.", self.report.read_text(encoding="utf-8"))

    def test_confirmed_upload(self):
        local, embedder = make_index()
        cloud = QdrantClient(":memory:")
        self.addCleanup(local.close)
        self.addCleanup(cloud.close)
        with mock.patch.object(config, "EMBEDDING_SIZE", embedder.dense_size), \
             mock.patch.object(vector_index, "collection_name", lambda *args: COLLECTION):
            code, out = self.run_command("--permission-confirmed", local=local, cloud=cloud)
        self.assertEqual(code, 0, out)
        self.assertIn("Uploaded 4 chunks from 2 files", out)
        self.assertIn("Chunks uploaded: 4", self.report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
