import unittest
from unittest import mock

from preppath import config
from preppath.topics.graph import Topic, TopicGraph
from preppath.topics.papers import Question
from preppath.topics.weights import pyq_weights

GRAPH = TopicGraph("CE361", [Topic(t, t.title(), "U", "") for t in ("rain", "floods", "wells", "uh")])


def question(paper, marks, topics, reviewed=False):
    return Question("q", paper, "f.pdf", "quiz", "2025", 1, "1", marks, "numerical",
                    topics, "text", reviewed=reviewed)


QUESTIONS = [
    question("p1", 6, ["rain"], reviewed=True),
    question("p1", 4, ["rain", "floods"]),  # 2 marks each
    question("p2", 10, ["floods"]),
    question("p2", None, ["wells"]),  # no marks: left out
    question("p2", 5, []),  # no topic: left out
]


class WeightTest(unittest.TestCase):
    def test_marks_shared_between_topics_and_counted(self):
        report = pyq_weights(QUESTIONS, GRAPH, blend=0)
        by_id = {w.topic_id: w for w in report.weights}
        self.assertEqual((report.papers, report.questions, report.total_marks), (2, 3, 20))
        self.assertEqual((report.reviewed, report.left_out), (1, 2))
        self.assertEqual((by_id["rain"].marks, by_id["rain"].questions, by_id["rain"].papers), (8, 2, 1))
        self.assertEqual((by_id["floods"].marks, by_id["floods"].papers), (12, 2))
        self.assertEqual(by_id["rain"].raw_share, 0.4)
        self.assertEqual(by_id["rain"].weight, 0.4)  # no blending
        self.assertEqual(by_id["wells"].weight, 0)

    def test_blending_toward_equal(self):
        report = pyq_weights(QUESTIONS, GRAPH, blend=2)  # 2 papers + 2: half and half
        by_id = {w.topic_id: w for w in report.weights}
        self.assertAlmostEqual(by_id["rain"].weight, (0.4 + 0.25) / 2)
        self.assertAlmostEqual(by_id["wells"].weight, 0.125)
        self.assertAlmostEqual(sum(w.weight for w in report.weights), 1)
        self.assertEqual([w.topic_id for w in report.weights], ["rain", "floods", "wells", "uh"])

    def test_setting_used_by_default_and_no_questions(self):
        with mock.patch.object(config, "PYQ_BLEND_PAPERS", 0):
            self.assertEqual(pyq_weights(QUESTIONS, GRAPH).weights[0].weight, 0.4)
        report = pyq_weights([], GRAPH)
        self.assertEqual([w.weight for w in report.weights], [0.25] * 4)

    def test_question_with_unknown_topic_is_left_out(self):
        report = pyq_weights([question("p1", 5, ["rain", "deleted-topic"])], GRAPH, blend=0)
        self.assertEqual((report.questions, report.left_out), (0, 1))


if __name__ == "__main__":
    unittest.main()
