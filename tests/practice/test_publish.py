import tempfile
import unittest
from pathlib import Path

from preppath.practice import publish
from preppath.practice.hints import TopicHints
from preppath.practice.questions import TopicQuestions
from tests.practice.test_questions import mcq, numerical
from tests.topics.test_publish import FakeClient

PASSAGES = [{"number": 1, "chunk_id": "c1", "drive_id": "d1", "file_name": "L7.pdf", "page": 3,
             "year": "2025", "doc_type": "slides"},
            {"number": 2, "chunk_id": "c2", "drive_id": "d2", "file_name": "Tut.pdf", "page": 1,
             "year": "2024", "doc_type": "tutorial"}]


def generated(status_by_id):
    questions = [dict(mcq(), question_id="rain-g1", status=status_by_id.get("rain-g1", "unreviewed")),
                 dict(numerical(), question_id="rain-g2", status=status_by_id.get("rain-g2", "unreviewed"))]
    return TopicQuestions("CE361", "rain", questions, PASSAGES, "m", "2026-12-03")


PYQ = {"course_code": "CE361", "question_id": "quiz-q1", "source": "pyq", "exam_type": "quiz", "year": "2025",
       "number": "1", "marks": 5.0, "type": "numerical", "topic_ids": ["rain"], "text": "Find f.",
       "solution": "2 cm/h", "file_name": "Quiz.pdf", "page": 1, "drive_id": "dq", "reviewed": True}


class RowsTest(unittest.TestCase):
    def test_only_approved_generated_questions_of_reviewed_topics(self):
        rows = publish.generated_rows("CE361", [generated({"rain-g1": "approved", "rain-g2": "rejected"})],
                                      {"rain"})
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["source"], row["exam_type"], row["number"], row["type"]),
                         ("generated", "none", "G1", "objective"))
        self.assertEqual((row["quick"], row["correct"], row["answer"]), (True, 0, None))
        self.assertEqual((row["file_name"], row["page"], row["drive_id"]), ("L7.pdf", 3, "d1"))
        self.assertEqual(row["sources"], [{"number": 1, "file_name": "L7.pdf", "page": 3, "drive_id": "d1",
                                           "year": "2025", "doc_type": "slides"}])
        self.assertEqual(publish.generated_rows("CE361", [generated({"rain-g1": "approved"})], {"snow"}), [])
        numeric = publish.generated_rows("CE361", [generated({"rain-g2": "approved"})], {"rain"})[0]
        self.assertEqual((numeric["type"], numeric["options"], numeric["correct"], numeric["answer"]),
                         ("numerical", [], None, 0.0883))

    def test_past_paper_rows_get_only_approved_hints(self):
        hints = TopicHints("CE361", "rain", [
            {"question_id": "quiz-q1", "hint": "Use Horton.", "next_step": "Put in f0.", "cites": [2],
             "notes": [], "status": "approved", "review_note": ""}], PASSAGES, "m", "2026-12-03")
        row = publish.with_hints([PYQ], [hints])[0]
        self.assertEqual((row["hint"], row["next_step"], row["sources"][0]["file_name"]),
                         ("Use Horton.", "Put in f0.", "Tut.pdf"))
        self.assertEqual(row["solution"], "2 cm/h")  # the paper's own answer stays the last rung
        hints.hints[0]["status"] = "unreviewed"
        self.assertEqual(publish.with_hints([PYQ], [hints])[0]["hint"], "")


class PublishTest(unittest.TestCase):
    def test_mirror_and_laptop_copy(self):
        client = FakeClient({"questions": ["quiz-q1", "old-g1"]})
        rows = publish.with_hints([PYQ], [])
        self.assertEqual(publish.publish(client, "CE361", rows), (1, 1))
        with tempfile.TemporaryDirectory() as folder:
            copy = publish.PublishedQuestions(Path(folder))
            self.assertIsNone(copy.questions("CE361"))
            copy.save("CE361", rows)
            self.assertEqual(copy.questions("CE361"), rows)


if __name__ == "__main__":
    unittest.main()
