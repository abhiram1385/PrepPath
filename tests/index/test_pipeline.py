"""The Phase 2 pipeline end to end, on invented files with a stand-in parser."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from qdrant_client import QdrantClient

from preppath.index import pipeline, vector_index
from preppath.index.chunk_store import ChunkStore
from preppath.index.models import HEADING, TEXT, Block
from preppath.ingest import models, review
from preppath.ingest.pipeline import CourseFiles
from preppath.ingest.store import Store
from tests.index.fakes import FakeEmbedder

TEXT_BY_FILE = {
    "notes": "Infiltration is the entry of water into the soil surface. " * 3,
    "paper": "Find the peak discharge of the unit hydrograph for the storm. " * 3,
    "draft": "An unapproved draft that must never be indexed. " * 3,
}


class PipelineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        self.files = CourseFiles("C1", self.data)
        self.store = Store(self.files.database)
        self.addCleanup(self.store.close)
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        self.embedder = FakeEmbedder()
        self.read = []
        for drive_id in TEXT_BY_FILE:
            self.add(drive_id)
        review.write_review_csv(self.store, "C1", self.files.review_csv)
        for drive_id in ("notes", "paper"):
            self.decide(drive_id, "yes")

    def add(self, drive_id, content=None):
        local = self.data / "raw" / "C1" / f"{drive_id}.pdf"
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(content or f"invented {drive_id}".encode())
        sha = hashlib.sha256(local.read_bytes()).hexdigest()
        name = f"{drive_id}.pdf"
        self.store.upsert_remote(
            "C1",
            models.RemoteFile(
                drive_id, name, f"C1/{name}", "application/pdf", "2025-01-01T00:00:00Z"
            ),
        )
        self.store.mark_downloaded("C1", drive_id, f"raw/C1/{name}", sha)
        self.store.save_analysis("C1", models.Analysis(drive_id, sha, True))
        self.store.save_label("C1", models.Label(drive_id, "lecture_notes", "midsem", "2025"))
        return local

    def decide(self, drive_id, approved):
        row = review.load_review(self.files.review_csv)[drive_id]
        review.save_review_decision(
            self.files.review_csv, drive_id, row["doc_type"], row["exam_type"],
            row["year"], approved,
        )

    def reader(self, path):
        """Stands in for Docling: one heading and one paragraph on page 1."""
        self.read.append(path.stem)
        blocks = [Block(1, HEADING, "Chapter", 1), Block(1, TEXT, TEXT_BY_FILE[path.stem])]
        return blocks, 1, set()

    def run_pipeline(self, progress=None):
        return pipeline.run(
            self.store, "C1", self.files, self.embedder, self.client,
            reader=self.reader, progress=progress,
        )

    def indexed_paths(self, summary):
        hits = vector_index.point_ids(self.client, summary.collection, "C1")
        with ChunkStore(self.files.database) as chunks:
            stored = chunks.chunks("C1")
        self.assertEqual(sorted(hits), sorted(c.chunk_id for c in stored))
        return sorted({c.path for c in stored})

    def test_only_approved_files_are_parsed_chunked_and_indexed(self):
        calls = []
        summary = self.run_pipeline(progress=lambda n, total, r: calls.append((n, total)))
        self.assertEqual(sorted(self.read), ["notes", "paper"])
        self.assertEqual(self.indexed_paths(summary), ["C1/notes.pdf", "C1/paper.pdf"])
        self.assertEqual(calls, [(1, 2), (2, 2)])
        self.assertEqual((summary.sync.added, summary.sync.removed), (2, 0))
        with ChunkStore(self.files.database) as chunks:
            chunk = chunks.chunks("C1", "notes")[0]
        self.assertEqual((chunk.page, chunk.heading, chunk.exam_type), (1, "Chapter", "midsem"))
        report = (self.data / "reports" / "C1_index.md").read_text(encoding="utf-8")
        self.assertIn("Files used: 2", report)

    def test_second_run_uses_the_cache_and_embeds_nothing(self):
        self.run_pipeline()
        embedded = self.embedder.embedded
        summary = self.run_pipeline()
        self.assertEqual(sorted(self.read), ["notes", "paper"])  # not parsed again
        self.assertTrue(all(f.from_cache for f in summary.used))
        self.assertEqual((summary.sync.added, summary.sync.kept), (0, 2))
        self.assertEqual(self.embedder.embedded, embedded)

    def test_withdrawn_approval_removes_the_file_everywhere(self):
        self.run_pipeline()
        self.decide("paper", "no")
        summary = self.run_pipeline()
        self.assertEqual(self.indexed_paths(summary), ["C1/notes.pdf"])
        self.assertEqual(summary.sync.removed, 1)

    def test_changed_copy_is_skipped_until_reviewed_again(self):
        self.run_pipeline()
        (self.data / "raw" / "C1" / "paper.pdf").write_bytes(b"edited on this laptop")
        summary = self.run_pipeline()
        skipped = {f.path: f.skipped for f in summary.skipped}
        self.assertIn("content changed", skipped["C1/paper.pdf"])
        self.assertEqual(self.indexed_paths(summary), ["C1/notes.pdf"])

    def test_without_an_embedder_chunks_are_saved_but_nothing_is_indexed(self):
        summary = pipeline.run(self.store, "C1", self.files, reader=self.reader)
        self.assertIsNone(summary.sync)
        with ChunkStore(self.files.database) as chunks:
            self.assertEqual(len(chunks.chunks("C1")), 2)


class ChunkStoreTest(unittest.TestCase):
    def test_courses_are_kept_apart(self):
        from tests.index.test_vector_index import make_chunks

        with ChunkStore(":memory:") as store:
            store.replace_course("C1", make_chunks("C1"))
            store.replace_course("C2", make_chunks("C2"))
            store.replace_course("C1", make_chunks("C1")[:1])
            self.assertEqual(len(store.chunks("C1")), 1)
            self.assertEqual(len(store.chunks("C2")), 3)
            self.assertEqual(store.chunks("C2"), make_chunks("C2"))


if __name__ == "__main__":
    unittest.main()
