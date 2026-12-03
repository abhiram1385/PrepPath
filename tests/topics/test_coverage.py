import unittest
from unittest import mock

from preppath import config
from preppath.index.models import Chunk
from preppath.topics.coverage import COVERED, MISSING, PARTIAL, topic_coverage
from preppath.topics.graph import Topic, TopicGraph
from preppath.topics.tagging import ChunkTags

GRAPH = TopicGraph("CE361", [Topic(t, t, "U", "") for t in ("rain", "wells", "floods", "darcy")])


def chunk(chunk_id, drive_id, doc_type):
    return Chunk(chunk_id, "CE361", drive_id, "h", "C/f.pdf", "f.pdf", 1, 0, "", "text", doc_type, "", "")


CHUNKS = [chunk("s1", "L1", "slides"), chunk("s2", "L1", "slides"), chunk("n1", "L2", "lecture_notes"),
          chunk("t1", "T1", "tutorial"), chunk("h1", "SCAN", "lecture_notes")]
TAGS = [ChunkTags("s1", ["rain"], {}), ChunkTags("s2", ["rain", "wells"], {}),
        ChunkTags("n1", ["rain"], {}), ChunkTags("t1", ["floods"], {}),
        ChunkTags("h1", ["darcy", "rain"], {}), ChunkTags("gone", ["wells"], {})]
CLOUD = {"s1", "s2", "n1", "t1", "gone"}


class CoverageTest(unittest.TestCase):
    def test_statuses_count_only_what_the_chat_can_cite(self):
        with mock.patch.object(config, "COVERAGE_COVERED_CHUNKS", 3):
            result = {c.topic_id: c for c in topic_coverage(TAGS, CHUNKS, GRAPH, CLOUD)}
        rain, wells, floods, darcy = (result[t] for t in ("rain", "wells", "floods", "darcy"))
        self.assertEqual((rain.status, rain.teaching_chunks, rain.teaching_files, rain.laptop_only_chunks),
                         (COVERED, 3, 2, 1))
        self.assertEqual((wells.status, wells.teaching_chunks), (PARTIAL, 1))  # "gone" is ignored
        self.assertEqual((floods.status, floods.other_chunks), (PARTIAL, 1))  # tutorial only
        self.assertEqual((darcy.status, darcy.laptop_only_chunks), (MISSING, 1))  # scan only
        self.assertEqual(rain.reason(), "3 slide or note chunks in 2 files; 0 other chunks; "
                                        "1 more on the laptop only")
        self.assertEqual(list(result), ["rain", "wells", "floods", "darcy"])
        self.assertEqual(wells.reason(), "1 slide or note chunk in 1 file; 0 other chunks")

    def test_threshold_comes_from_config(self):
        with mock.patch.object(config, "COVERAGE_COVERED_CHUNKS", 1):
            result = {c.topic_id: c.status for c in topic_coverage(TAGS, CHUNKS, GRAPH, CLOUD)}
        self.assertEqual(result["wells"], COVERED)


if __name__ == "__main__":
    unittest.main()
