import tempfile
import unittest
from pathlib import Path

from preppath.topics import graph
from preppath.topics.graph import GraphError, Topic, TopicGraph


def topic(topic_id, *needs, unit="U1"):
    return Topic(topic_id, topic_id.replace("-", " ").title(), unit, "d", list(needs))


def make(*topics):
    return TopicGraph("CE361", list(topics))


class CycleTest(unittest.TestCase):
    def test_no_loop(self):
        self.assertIsNone(graph.find_cycle([topic("a"), topic("b", "a"), topic("c", "a", "b")]))

    def test_two_topic_loop_is_named_in_order(self):
        self.assertEqual(graph.find_cycle([topic("a", "b"), topic("b", "a")]), ["a", "b", "a"])

    def test_longer_loop_behind_a_clean_start(self):
        loop = graph.find_cycle([topic("x"), topic("a", "x", "b"), topic("b", "c"), topic("c", "a")])
        self.assertEqual(loop[0], loop[-1])
        self.assertEqual(set(loop), {"a", "b", "c"})

    def test_shared_prerequisite_is_not_a_loop(self):
        # a and b both need c; d needs a and b (a diamond).
        self.assertIsNone(graph.find_cycle([topic("c"), topic("a", "c"), topic("b", "c"),
                                            topic("d", "a", "b")]))

    def test_self_links_and_unknown_ids_are_left_to_problems(self):
        self.assertIsNone(graph.find_cycle([topic("a", "a", "ghost")]))

    def test_long_chain_does_not_hit_recursion_limits(self):
        chain = [topic("t0")] + [topic(f"t{i}", f"t{i - 1}") for i in range(1, 3000)]
        self.assertIsNone(graph.find_cycle(chain))


class ProblemsTest(unittest.TestCase):
    def test_clean_graph_has_none(self):
        self.assertEqual(graph.problems(make(topic("a"), topic("b", "a"))), [])

    def test_each_problem_is_reported(self):
        bad = make(topic("a", "a"), topic("a"), topic("b", "ghost"), Topic("Bad ID", "", "", "d"))
        text = " ".join(graph.problems(bad))
        self.assertIn("lists itself", text)
        self.assertIn("used twice", text)
        self.assertIn("unknown topic 'ghost'", text)
        self.assertIn("lower case words", text)
        self.assertIn("has no name", text)
        self.assertIn("has no unit", text)

    def test_loop_is_a_problem(self):
        self.assertIn("Prerequisite loop: a -> b -> a",
                      " ".join(graph.problems(make(topic("a", "b"), topic("b", "a")))))


class StudyOrderTest(unittest.TestCase):
    def test_prerequisites_come_first_and_syllabus_order_otherwise(self):
        g = make(topic("floods", "probability"), topic("intro"), topic("probability"),
                 topic("routing", "floods"))
        self.assertEqual(graph.study_order(g), ["intro", "probability", "floods", "routing"])

    def test_loop_is_refused(self):
        with self.assertRaisesRegex(GraphError, "loop"):
            graph.study_order(make(topic("a", "b"), topic("b", "a")))


class SlugTest(unittest.TestCase):
    def test_slug(self):
        self.assertEqual(graph.slug("Horton's Equation (Infiltration)"), "horton-s-equation-infiltration")
        self.assertEqual(graph.slug("  "), "")


class SaveLoadTest(unittest.TestCase):
    def test_round_trip_and_refusal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "topics" / "CE361.json"
            good = make(topic("a"), topic("b", "a"))
            good.notes = ["n"]
            graph.save(good, path)
            self.assertEqual(graph.load(path), good)
            looped = make(topic("a", "b"), topic("b", "a"))
            with self.assertRaises(GraphError):
                graph.save(looped, path)
            self.assertEqual(graph.load(path), good)  # the good file was not touched
            graph.save(looped, path, allow_problems=True)  # drafts may be saved
            self.assertEqual(graph.load(path), looped)


if __name__ == "__main__":
    unittest.main()
