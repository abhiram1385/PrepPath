import csv
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.index import vector_index
from preppath.index.models import Chunk
from preppath.topics import tagging
from preppath.topics.graph import Topic, TopicGraph


def chunk(chunk_id, name, text, doc_type="slides"):
    return Chunk(chunk_id, "CE361", "d", "h", f"C/{name}", name, 1, 0, "", text, doc_type, "", "")


class WordReranker:
    """Scores 3 for each word of the topic name found in the text, minus 2."""

    def __init__(self):
        self.calls = 0

    def scores(self, question, texts):
        self.calls += 1
        words = question.split(":")[0].lower().split()
        return [3.0 * sum(w in t.lower() for w in words) - 2.0 for t in texts]


GRAPH = TopicGraph("CE361", [
    Topic("rain", "Rain", "U", "", lectures=["L1.pdf"]),
    Topic("floods", "Floods", "U", "", lectures=["L2.pdf"]),
])


class ChooseTest(unittest.TestCase):
    def test_best_then_close_second_only(self):
        with mock.patch.multiple(config, TOPIC_TAG_MIN_SCORE=0.0, TOPIC_TAG_MARGIN=1.5, TOPIC_TAG_MAX=2):
            self.assertEqual(tagging.choose({"a": 5.0, "b": 4.0, "c": 3.9}), ["a", "b"])
            self.assertEqual(tagging.choose({"a": 5.0, "b": 3.0}), ["a"])
            self.assertEqual(tagging.choose({"a": -0.5, "b": -1.0}), [])
            self.assertEqual(tagging.choose({"a": 1.0, "b": -0.2}), ["a"])  # b is close but too low
            self.assertEqual(tagging.choose({}), [])


class ScoreTest(unittest.TestCase):
    def test_lecture_bonus_and_one_call_per_topic(self):
        chunks = [chunk("c1", "L1.pdf", "rain gauges"), chunk("c2", "L2.pdf", "rain on floods"),
                  chunk("c3", "Admin.pdf", "timetable")]
        reranker = WordReranker()
        with mock.patch.multiple(config, TOPIC_LECTURE_BONUS=2.0, TOPIC_TAG_MIN_SCORE=0.0,
                                 TOPIC_TAG_MARGIN=1.5, TOPIC_TAG_MAX=2):
            tags = tagging.score_chunks(chunks, GRAPH, reranker)
        self.assertEqual(reranker.calls, 2)
        self.assertEqual(tags[0].scores, {"rain": 3.0, "floods": -2.0})  # 1 + bonus 2
        self.assertEqual(tags[0].topic_ids, ["rain"])
        self.assertEqual(tags[1].scores, {"rain": 1.0, "floods": 3.0})
        self.assertEqual(tags[1].topic_ids, ["floods"])  # rain is 2 behind: outside the margin
        self.assertEqual(tags[2].topic_ids, [])


class RetagTest(unittest.TestCase):
    def test_chooses_again_from_saved_scores(self):
        saved = [tagging.ChunkTags("c1", [], {"a": -3.0, "b": -9.0})]
        with mock.patch.multiple(config, TOPIC_TAG_MIN_SCORE=-5.0, TOPIC_TAG_MARGIN=1.5, TOPIC_TAG_MAX=2):
            self.assertEqual(tagging.retag(saved)[0].topic_ids, ["a"])


class FilesTest(unittest.TestCase):
    def test_save_load_summary_and_spot_check(self):
        chunks = [chunk(f"c{i}", "L1.pdf", f"rain {i}") for i in range(5)]
        chunks.append(chunk("c9", "H.pdf", "office hours", doc_type="handout"))
        tags = [tagging.ChunkTags(c.chunk_id, ["rain"] if c.doc_type == "slides" else [], {"rain": 1.0})
                for c in chunks]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t" / "CE361_tags.json"
            tagging.save_tags(tags, path)
            self.assertEqual(tagging.load_tags(path), tags)

            sheet = Path(folder) / "eval" / "CE361_topic_tags.csv"
            self.assertEqual(tagging.write_spot_check(tags, chunks, GRAPH, sheet, size=4), 4)
            self.assertIsNone(tagging.spot_check_result(sheet))
            self.assertEqual(tagging.write_spot_check(tags, chunks, GRAPH, sheet, size=4), 4)  # unjudged: rewritten
            with open(sheet, encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            for row, answer in zip(rows, ("yes", "yes", "partly", "no")):
                row["correct"] = answer
            with open(sheet, "w", encoding="utf-8-sig", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            self.assertEqual(tagging.spot_check_result(sheet), (2, 1, 4))
            self.assertEqual(tagging.write_spot_check(tags, chunks, GRAPH, sheet, size=4), 0)  # judged: kept
        lines = tagging.summary(tags, chunks, GRAPH)
        self.assertIn("   5  Rain", lines)
        self.assertIn("untagged: 1 handout", lines)


class FakeQdrant:
    def __init__(self, ids):
        self.ids, self.calls = ids, []

    def collection_exists(self, name):
        return True

    def scroll(self, name, **kwargs):
        return [types.SimpleNamespace(id=i) for i in self.ids], None

    def set_payload(self, name, payload, points):
        self.calls.append((payload["topic_ids"], sorted(points)))


class PayloadTest(unittest.TestCase):
    def test_groups_by_topics_and_skips_missing_points(self):
        client = FakeQdrant(["a", "b", "c"])
        updated = vector_index.set_topic_ids(client, "col", "CE361",
                                             {"a": ["rain"], "b": ["rain"], "c": [], "z": ["rain"]})
        self.assertEqual(updated, 3)
        self.assertEqual(sorted(client.calls), [([], ["c"]), (["rain"], ["a", "b"])])


if __name__ == "__main__":
    unittest.main()
