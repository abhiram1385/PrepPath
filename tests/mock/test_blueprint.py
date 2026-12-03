"""The mock paper blueprint, on invented papers and topics."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.mock import blueprint as plan
from preppath.mock.blueprint import NUMERICAL, OPTIONS, THEORY, TRUEFALSE, ObservedQuestion, PaperHeader
from preppath.topics.graph import Topic, TopicGraph
from preppath.topics.papers import Paper, Question

GRAPH = TopicGraph("XY101", [
    Topic("cycle", "Water cycle", "Intro", "d"),
    Topic("rain", "Rainfall", "Rain", "d", ["cycle"]),
    Topic("gauges", "Rain gauges", "Rain", "d", ["rain"]),
    Topic("floods", "Floods", "Floods", "d", ["rain"]),
    Topic("routing", "Routing", "Floods", "d", ["floods"]),
    Topic("wells", "Wells", "Groundwater", "d", ["cycle"]),
], "draft", [])


def paper(first_page, exam="endsem", year="2025", drive="d1", more=""):
    return Paper(drive, "Paper.pdf", exam, year, [first_page, more], False)


def header(drive, exam, part="", marks=None, minutes=None, negative=False, multiple=False, year="2025"):
    return PaperHeader(drive, exam, year, "P.pdf", part, marks, minutes, negative, multiple)


def seen(drive, exam, number, kind, marks, topics):
    return ObservedQuestion(drive, exam, number, kind, marks, topics)


class HeaderTest(unittest.TestCase):
    def test_reads_marks_time_part_and_rules(self):
        h = plan.header(paper("CE 361A Final Examination: Part II Nov 24; Total Marks 70, Duration: 2 hours"))
        self.assertEqual((h.part, h.marks, h.minutes, h.negative), ("II", 70.0, 120, False))
        h = plan.header(paper("Final Examination: Part-I; Max Marks 20, Duration 60 min. Part - I have "
                              "negative marking."))
        self.assertEqual((h.part, h.marks, h.minutes, h.negative), ("I", 20.0, 60, True))
        h = plan.header(paper("Mid-Semester Examination | Full Marks: 45 | Time: 120 minutes", exam="midsem",
                              more="Tick the correct option(s)."))
        self.assertEqual((h.part, h.marks, h.minutes, h.multiple), ("", 45.0, 120, True))
        self.assertEqual(h.label, "midsem 2025")

    def test_missing_header_values(self):
        h = plan.header(paper("Quiz on rainfall"))
        self.assertEqual((h.part, h.marks, h.minutes), ("", None, None))

    def test_observed_kinds(self):
        rows = [Question("q1", "d1", "P.pdf", "endsem", "2025", 1, "i", 0.5, "objective", ["rain"], "t", "TRUE", True),
                Question("q2", "d1", "P.pdf", "endsem", "2025", 1, "4", 3.0, "objective", ["rain"], "t", "(c)", True),
                Question("q3", "d1", "P.pdf", "endsem", "2025", 1, "5", 4.0, "numerical", ["rain"], "t", "", True),
                Question("q4", "d1", "P.pdf", "endsem", "2025", 1, "6", 2.0, "derivation", ["rain"], "t", "", True),
                Question("q5", "d1", "P.pdf", "endsem", "2025", 1, "7", 2.0, "numerical", ["rain"], "t", "", False),
                Question("q6", "d1", "P.pdf", "endsem", "2025", 1, "8", None, "numerical", ["rain"], "t", "", True)]
        self.assertEqual([q.kind for q in plan.observed(rows)], [TRUEFALSE, OPTIONS, NUMERICAL, THEORY])


class ScopeTest(unittest.TestCase):
    def test_draft_follows_marks_then_unit_then_the_topic_before(self):
        questions = [seen("m", "midsem", "1", NUMERICAL, 10, ["rain"]),
                     seen("m", "midsem", "2", NUMERICAL, 2, ["floods"]),
                     seen("e", "endsem", "1", NUMERICAL, 5, ["floods"]),
                     seen("e", "endsem", "2", NUMERICAL, 5, ["routing", "floods"]),
                     seen("q", "quiz", "1", NUMERICAL, 9, ["wells"])]  # a quiz decides nothing
        scope = plan.draft_scope(GRAPH, questions)
        self.assertEqual(scope["rain"], "midsem")
        self.assertEqual(scope["floods"], "endsem")  # 7.5 endsem marks against 2 midsem marks
        self.assertEqual(scope["gauges"], "midsem")  # its unit's tested topic is in the midsem
        self.assertEqual(scope["cycle"], "midsem")  # no topic of its unit was tested: the first exam
        self.assertEqual(scope["wells"], "endsem")  # nor of its unit: the topic before it (routing)


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.headers = [header("e1", "endsem", "I", 4, 30, negative=True),
                        header("e2", "endsem", "II", 20, 60, year="2023"),
                        header("m1", "midsem", "", 10, 60, multiple=True)]
        self.questions = [seen("e1", "endsem", "i", TRUEFALSE, 0.5, ["floods"]),
                          seen("e1", "endsem", "ii", TRUEFALSE, 0.5, ["routing"]),
                          seen("e1", "endsem", "iii", OPTIONS, 3, ["floods"]),
                          seen("e2", "endsem", "1", NUMERICAL, 6, ["routing"]),
                          seen("e2", "endsem", "2", NUMERICAL, 3, ["wells"]),
                          seen("m1", "midsem", "1", OPTIONS, 1, ["rain"]),
                          seen("m1", "midsem", "2", NUMERICAL, 9, ["rain"])]
        self.scope = {"cycle": "midsem", "rain": "midsem", "gauges": "midsem", "floods": "endsem",
                      "routing": "endsem", "wells": "endsem"}
        self.available = {"cycle", "rain", "floods", "routing", "wells"}  # gauges has no material

    def build(self, exam):
        return plan.build("XY101", exam, GRAPH, self.headers, self.questions, self.scope, self.available)

    def test_sections_follow_the_parts(self):
        b = self.build("endsem")
        self.assertEqual([(s.name, s.marks, s.minutes, s.negative) for s in b.sections],
                         [("Part I", 4, 30, True), ("Part II", 20, 60, False)])
        self.assertEqual((b.marks, b.minutes), (24, 90))
        for section in b.sections:
            self.assertAlmostEqual(sum(s.marks for s in b.slots if s.section == section.name), section.marks)

    def test_pattern_repeats_and_is_trimmed_to_the_marks(self):
        b = self.build("endsem")
        part_two = [(s.kind, s.marks, s.parts) for s in b.slots if s.section == "Part II"]
        # 6 + 3 + 6 + 3 = 18, then 2 marks are left: the last slot is cut to fit
        self.assertEqual(part_two, [(NUMERICAL, 6, 2), (NUMERICAL, 3, 1), (NUMERICAL, 6, 2), (NUMERICAL, 3, 1),
                                    (NUMERICAL, 2, 1)])
        self.assertIn("endsem 2023 Part II: the file holds 9 of its 20 marks; the rest of the section repeats "
                      "that pattern.", b.notes)
        self.assertEqual(plan._parts(NUMERICAL, 10), 3)

    def test_rules_per_slot(self):
        b = self.build("endsem")
        tf = [s for s in b.slots if s.kind == TRUEFALSE]
        self.assertTrue(all(s.negative for s in tf))
        self.assertFalse(any(s.negative for s in b.slots if s.kind != TRUEFALSE))
        midsem = self.build("midsem")
        self.assertTrue(all(s.multiple for s in midsem.slots if s.kind == OPTIONS))

    def test_topics_spread_and_material(self):
        b = self.build("endsem")
        tf = [s.topic_id for s in b.slots if s.kind == TRUEFALSE]
        self.assertEqual(len(set(tf)), len(tf))  # one section's TRUE/FALSE items cover different topics
        self.assertTrue({s.topic_id for s in b.slots} <= {"floods", "routing", "wells"})
        self.assertAlmostEqual(sum(b.topic_marks.values()), b.marks, places=1)
        midsem = self.build("midsem")
        self.assertNotIn("gauges", {s.topic_id for s in midsem.slots})
        self.assertIn("No material to write questions from, so not in the mock: gauges.", midsem.notes)
        self.assertGreater(midsem.topic_marks["rain"], midsem.topic_marks["cycle"])  # past marks count
        self.assertGreater(midsem.topic_marks["cycle"], 0)  # an untested topic in scope still gets some

    def test_warning_with_few_papers(self):
        self.assertIn("only 2 past endsem papers (endsem 2025 Part I; endsem 2023 Part II)", self.build("endsem").warning)
        with mock.patch.object(config, "MOCK_MIN_PAPERS", 2):
            self.assertEqual(self.build("endsem").warning, "")

    def test_no_paper_or_no_time(self):
        self.headers = [h for h in self.headers if h.exam_type != "midsem"]
        b = self.build("midsem")
        self.assertEqual(b.slots, [])
        self.assertIn("no mock midsem can be made", b.warning)
        self.headers = [header("m1", "midsem", "", 10, None)]
        b = self.build("midsem")
        self.assertEqual(b.minutes, 30)
        self.assertIn("midsem 2025: the header gives no time limit; set to 3 minutes a mark.", b.notes)

    def test_saved_and_rebuilt(self):
        setup = plan.MockSetup("XY101", self.headers, self.questions, self.scope, sorted(self.available), {})
        setup = setup.rebuilt(GRAPH)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "XY101" / "blueprint.json"
            plan.save_setup(setup, path)
            loaded = plan.load_setup(path)
        self.assertEqual(loaded, setup)
        moved = loaded.rebuilt(GRAPH, {**self.scope, "wells": plan.NOT_IN_MOCK})
        self.assertNotIn("wells", {s.topic_id for s in moved.blueprints["endsem"].slots})
        self.assertEqual(moved.scope["wells"], plan.NOT_IN_MOCK)


if __name__ == "__main__":
    unittest.main()
