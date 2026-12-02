import unittest

from qdrant_client import QdrantClient

from preppath import config
from preppath.index import chunker, vector_index
from preppath.index.chunk_store import ChunkStore
from preppath.index.models import TEXT, Block, PageQuality, ParsedFile
from tests.index.fakes import FakeEmbedder

TEXTS = {
    1: "Horton's equation describes infiltration capacity decaying with time.",
    2: "The unit hydrograph is the direct runoff from one centimetre of rain.",
    3: "Evaporation from a lake is measured with a class A pan.",
}


def make_chunks(course="C1", sha="h1", texts=TEXTS):
    parsed = ParsedFile(
        sha, 1, len(texts),
        [Block(page, TEXT, text) for page, text in texts.items()],
        [PageQuality(page, 60, 1.0, 0.0) for page in texts],
    )
    source = chunker.Source(course, f"f-{course}", sha, "C/a.pdf", "a.pdf", "slides", "endsem", "")
    return chunker.chunk_file(parsed, source)


class VectorIndexTest(unittest.TestCase):
    def setUp(self):
        self.client = QdrantClient(":memory:")
        self.addCleanup(self.client.close)
        self.embedder = FakeEmbedder()
        self.name = vector_index.collection_name("BAAI/bge-small-en-v1.5", "Qdrant/bm25")

    def sync(self, chunks, course="C1"):
        return vector_index.sync_course(self.client, self.name, course, chunks, self.embedder)

    def test_name_includes_both_models(self):
        self.assertEqual(self.name, "preppath_chunks__bge-small-en-v1-5__bm25")

    def test_sync_adds_then_keeps_without_embedding_again(self):
        chunks = make_chunks()
        self.assertEqual(vars(self.sync(chunks)), {"added": 3, "removed": 0, "kept": 0})
        self.assertEqual(vars(self.sync(chunks)), {"added": 0, "removed": 0, "kept": 3})
        self.assertEqual(self.embedder.embedded, 3)
        self.assertEqual(len(vector_index.point_ids(self.client, self.name, "C1")), 3)

    def test_changed_file_replaces_its_points_and_other_courses_are_untouched(self):
        self.sync(make_chunks("C2"), course="C2")
        self.sync(make_chunks())
        result = self.sync(make_chunks(sha="h2"))
        self.assertEqual(vars(result), {"added": 3, "removed": 3, "kept": 0})
        self.assertEqual(len(vector_index.point_ids(self.client, self.name, "C2")), 3)
        self.assertEqual(vars(self.sync([])), {"added": 0, "removed": 3, "kept": 0})

    def test_dense_and_sparse_search_find_the_right_page_in_the_course(self):
        self.sync(make_chunks())
        self.sync(make_chunks("C2"), course="C2")
        for using in (config.DENSE_VECTOR, config.SPARSE_VECTOR):
            with self.subTest(using=using):
                hits = vector_index.search(
                    self.client, self.name, self.embedder,
                    "unit hydrograph direct runoff", "C1", using, limit=3,
                )
                self.assertEqual(hits[0].payload["page"], 2)
                self.assertEqual({h.payload["course_code"] for h in hits}, {"C1"})
                self.assertEqual(hits[0].payload["exam_type"], "endsem")

    def test_wrong_vector_size_is_refused(self):
        vector_index.ensure_collection(self.client, self.name, 16)
        with self.assertRaises(ValueError):
            vector_index.ensure_collection(self.client, self.name, 384)


class ChunkStoreTest(unittest.TestCase):
    def test_replace_and_read_back(self):
        with ChunkStore(":memory:") as store:
            store.replace_course("C1", make_chunks())
            store.replace_course("C2", make_chunks("C2"))
            store.replace_course("C1", make_chunks()[:1])
            self.assertEqual(store.chunks("C1"), make_chunks()[:1])
            self.assertEqual(len(store.chunks("C2", "f-C2")), 3)
            self.assertEqual(store.chunks("C2", "other"), [])


if __name__ == "__main__":
    unittest.main()
