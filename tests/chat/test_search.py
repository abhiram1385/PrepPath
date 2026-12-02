import unittest
from unittest import mock

from preppath import config
from preppath.chat import search
from preppath.chat.search import DENSE, HYBRID, RERANKED, Passage, Searcher
from tests.chat.fakes import COLLECTION, COURSE, FakeReranker, make_chunks, make_index


class SearchTest(unittest.TestCase):
    def setUp(self):
        other = [c for c in make_chunks("ZZ999")]
        self.client, self.embedder = make_index([("ZZ999", other)])
        self.addCleanup(self.client.close)
        self.reranker = FakeReranker()
        self.searcher = Searcher(self.client, COLLECTION, self.embedder, self.reranker)

    def test_every_mode_finds_the_right_page_with_its_source(self):
        for mode in search.MODES:
            with self.subTest(mode=mode):
                # The fake dense model has 16 hashed dimensions, so the question
                # repeats the page's words to rise above hash collisions.
                found = self.searcher.search(
                    "Darcy's law: discharge per unit area, hydraulic conductivity, gradient",
                    COURSE, mode, limit=3)
                self.assertEqual((found[0].path, found[0].page), ("XY101/groundwater.pdf", 2))
                self.assertEqual(found[0].source, "groundwater.pdf, page 2")
                self.assertEqual(found[0].link,
                                 "https://drive.google.com/file/d/drive-groundwater/view")
                self.assertLessEqual(len(found), 3)

    def test_only_the_students_course_is_searched(self):
        found = self.searcher.search("Darcy's law", COURSE, HYBRID, limit=10)
        self.assertEqual(len(found), 5)  # the five XY101 pages, none of ZZ999's copies
        self.assertEqual(len({p.chunk_id for p in found}), 5)

    def test_rerank_reorders_the_fused_candidates_and_records_scores(self):
        found = self.searcher.search("class A pan diameter", COURSE, RERANKED)
        self.assertEqual(found[0].heading, "Pan evaporation")
        scores = [p.rerank_score for p in found]
        self.assertEqual(scores, sorted(scores, reverse=True))
        question, texts = self.reranker.calls[0]
        self.assertEqual(question, "class A pan diameter")
        self.assertIn("Pan evaporation\nA class A pan", "\n".join(texts))

    def test_only_the_top_candidates_are_reranked(self):
        with mock.patch.object(config, "RERANK_CANDIDATES", 2):
            self.searcher.search("aquifer", COURSE, RERANKED)
        self.assertEqual(len(self.reranker.calls[0][1]), 2)

    def test_dense_scores_are_kept_and_hybrid_adds_keyword_only_hits(self):
        dense = self.searcher.search("phi index", COURSE, DENSE, limit=10)
        self.assertTrue(all(p.dense_score is not None for p in dense))
        hybrid = self.searcher.search("phi index", COURSE, HYBRID, limit=10)
        self.assertEqual(hybrid[0].heading, "Phi index")
        self.assertEqual(hybrid[0].quality, ["ocr"])

    def test_bad_mode_or_missing_reranker(self):
        with self.assertRaises(ValueError):
            self.searcher.search("q", COURSE, "magic")
        with self.assertRaises(ValueError):
            Searcher(self.client, COLLECTION, self.embedder).search("q", COURSE, RERANKED)


class SpellOutTest(unittest.TestCase):
    def test_symbols_are_written_as_words(self):
        self.assertEqual(search.spell_out("𝜙-index"), "phi-index")  # math italic phi
        self.assertEqual(search.spell_out("φ index and Φ"), "phi index and phi")
        self.assertEqual(search.spell_out("Δt = 2 h, μ = 0.3, σ²"), "delta t = 2 h, mu = 0.3, sigma 2")
        self.assertEqual(search.spell_out("xσy"), "x sigma y")
        self.assertEqual(search.spell_out("λς"), "lambda sigma")
        self.assertEqual(search.spell_out("𝐻 = 5 m"), "H = 5 m")  # math italic H
        self.assertEqual(search.spell_out("plain text"), "plain text")

    def test_the_reranker_reads_spelled_out_text(self):
        client, embedder = make_index()
        self.addCleanup(client.close)
        reranker = FakeReranker()
        Searcher(client, COLLECTION, embedder, reranker).search("What is the φ index?", COURSE)
        question, texts = reranker.calls[0]
        self.assertEqual(question, "What is the phi index?")


class SupportTest(unittest.TestCase):
    def passage(self, dense=None, rerank=None):
        return Passage("id", "p.pdf", "p.pdf", 1, "", "t", "d", dense_score=dense,
                       rerank_score=rerank)

    def test_support_uses_the_mode_score(self):
        passages = [self.passage(0.7, -1.0), self.passage(0.9, 3.0), self.passage(None, 5.0)]
        self.assertEqual(search.support_score(passages, DENSE), 0.9)
        self.assertEqual(search.support_score(passages, HYBRID), 0.9)
        self.assertEqual(search.support_score(passages, RERANKED), 5.0)
        self.assertIsNone(search.support_score([], RERANKED))

    def test_threshold_decides(self):
        passages = [self.passage(0.8, 0.5)]
        self.assertTrue(search.is_supported(passages, DENSE, threshold=0.8))
        self.assertFalse(search.is_supported(passages, DENSE, threshold=0.81))
        self.assertFalse(search.is_supported([], RERANKED))
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {RERANKED: 1.0}):
            self.assertFalse(search.is_supported(passages, RERANKED))


if __name__ == "__main__":
    unittest.main()
