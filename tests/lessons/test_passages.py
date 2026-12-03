import unittest
from unittest import mock

from preppath import config
from preppath.index.models import Chunk
from preppath.lessons.passages import enough, natural, topic_passages
from preppath.topics.tagging import ChunkTags


def chunk(chunk_id, name, doc_type, year="2025", page=1, text="x" * 100):
    return Chunk(chunk_id, "CE361", "d" + chunk_id, "h", f"C/{name}", name, page, 0, "head", text,
                 doc_type, "", year)


CHUNKS = [chunk("a", "Lecture_11.pdf", "slides"), chunk("b", "Lecture_9.pdf", "slides"),
          chunk("c", "Notes.pdf", "lecture_notes", year="2023"), chunk("d", "Tut.pdf", "tutorial"),
          chunk("e", "Handout.pdf", "handout"), chunk("f", "Scan.pdf", "slides"),
          chunk("g", "Lecture_2.pdf", "slides")]
TAGS = [ChunkTags(c.chunk_id, ["rain"], {"rain": float(i)}) for i, c in enumerate(CHUNKS)]
TAGS.append(ChunkTags("z", ["floods"], {"floods": 9.0}))
CITABLE = {"a", "b", "c", "d", "e", "g"}  # f is laptop only


class PassagesTest(unittest.TestCase):
    def test_order_groups_and_limits(self):
        with mock.patch.multiple(config, LESSON_TEACHING_PASSAGES=3, LESSON_WORKED_PASSAGES=1,
                                 LESSON_PASSAGE_CHARS=10000):
            passages = topic_passages("rain", TAGS, CHUNKS, CITABLE)
        # best 3 teaching chunks (g, c, b by score), newest year first, lecture numbers in order;
        # then the tutorial; the handout, the laptop-only scan and the weaker slide are left out
        self.assertEqual([p.chunk_id for p in passages], ["g", "b", "c", "d"])
        self.assertEqual([p.number for p in passages], [1, 2, 3, 4])
        self.assertEqual(passages[1].label(), "[2] Lecture_9.pdf, page 1 (slides, 2025)")

    def test_character_budget_and_enough(self):
        with mock.patch.multiple(config, LESSON_PASSAGE_CHARS=250, LESSON_MIN_CHARS=150):
            passages = topic_passages("rain", TAGS, CHUNKS, CITABLE)
            self.assertEqual(len(passages), 2)
            self.assertTrue(enough(passages))
            self.assertFalse(enough(passages[:1]))

    def test_natural_order(self):
        names = ["Lecture_11.pdf", "Lecture_9.pdf", "lecture_10.pdf"]
        self.assertEqual(sorted(names, key=natural), ["Lecture_9.pdf", "lecture_10.pdf", "Lecture_11.pdf"])


if __name__ == "__main__":
    unittest.main()
