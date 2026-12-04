import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.chat import evaluate
from preppath.chat.chat import Chat
from preppath.chat.evaluate import Item
from preppath.chat.search import RERANKED, Searcher
from scripts import evaluate_chat
from tests.chat.fakes import COLLECTION, COURSE, FakeLLM, FakeReranker, make_index

RETRIEVAL_HEADER = ("question", "file", "pages", "source", "notes", "also")
ANSWER_HEADER = ("question", "answerable", "file", "pages", "also", "key_points", "kind", "notes")


def write(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(header)
        writer.writerows(rows)


class SplitAndTuneTest(unittest.TestCase):
    def test_split_is_fixed_by_the_text(self):
        self.assertEqual(evaluate.split("What is K?"), evaluate.split("  what is   k? "))
        halves = {evaluate.split(f"question {n}") for n in range(20)}
        self.assertEqual(halves, {evaluate.TUNE, evaluate.REPORT})

    def test_threshold_separates_answerable_from_not(self):
        scored = [(0.9, True), (0.8, True), (0.4, False), (0.3, False), (None, False)]
        threshold, accuracy = evaluate.tune_threshold(scored)
        self.assertEqual(accuracy, 1.0)
        self.assertTrue(0.4 < threshold < 0.8)
        self.assertAlmostEqual(threshold, 0.6)  # middle of the gap

    def test_threshold_with_overlap_and_edge_cases(self):
        threshold, accuracy = evaluate.tune_threshold([(0.9, True), (0.5, False), (0.7, True), (0.8, False)])
        self.assertEqual(accuracy, 0.75)
        self.assertEqual(evaluate.tune_threshold([]), (None, 0.0))
        self.assertEqual(evaluate.tune_threshold([(None, True)]), (None, 0.0))

    def test_first_right_rank_uses_every_place(self):
        page = lambda path, n: type("P", (), {"path": path, "page": n})()
        item = Item("q", True, (("a.pdf", (2,)), ("b.pdf", (5, 6))))
        self.assertEqual(evaluate.first_right_rank([page("a.pdf", 1), page("b.pdf", 6)], item), 2)
        self.assertIsNone(evaluate.first_right_rank([page("a.pdf", 1)], item))


class LoadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)

    def test_loads_both_files(self):
        write(self.dir / "r.csv", RETRIEVAL_HEADER,
              [("What is K?", "C/a.pdf", "2", "paper", "", "C/b.pdf @ 3")])
        write(self.dir / "a.csv", ANSWER_HEADER, [
            ("Define phi index", "yes", "C/a.pdf", "4", "", "a rate", "own", ""),
            ("What is quicksort?", "no", "", "", "", "", "off_topic", ""),
            ("", "", "", "", "", "", "", ""),
        ])
        items = evaluate.load_items(self.dir / "r.csv", self.dir / "a.csv")
        self.assertEqual(items, [
            Item("What is K?", True, (("C/a.pdf", (2,)), ("C/b.pdf", (3,))), retrieval_only=True),
            Item("Define phi index", True, (("C/a.pdf", (4,)),), "a rate", "own"),
            Item("What is quicksort?", False, (), "", "off_topic"),
        ])

    def test_bad_rows_are_named(self):
        for row, message in (
            (("Q", "maybe", "", "", "", "", "", ""), "answerable must be yes or no"),
            (("Q", "yes", "", "1", "", "", "", ""), "needs the file"),
            (("Q", "yes", "C/a.pdf", "x", "", "", "", ""), "page 'x'"),
        ):
            with self.subTest(message=message):
                write(self.dir / "a.csv", ANSWER_HEADER, [row])
                with self.assertRaisesRegex(evaluate.EvalFileError, f"row 2: .*{message}"):
                    evaluate.load_answer_items(self.dir / "a.csv")
        with self.assertRaisesRegex(evaluate.EvalFileError, "No question file"):
            evaluate.load_answer_items(self.dir / "missing.csv")


class EvaluateTest(unittest.TestCase):
    def setUp(self):
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())
        texts = [
            ("class A pan diameter 1220 mm", True, "XY101/evaporation.pdf", 1),
            ("phi index rainfall rate runoff", True, "XY101/infiltration.pdf", 4),
            ("Darcy's law hydraulic conductivity gradient", True, "XY101/groundwater.pdf", 2),
            ("confined aquifer impermeable layers", True, "XY101/groundwater.pdf", 1),
            ("Horton's equation infiltration capacity", True, "XY101/infiltration.pdf", 3),
        ]
        self.items = [Item(t, a, ((f, (p,)),), kind="own") for t, a, f, p in texts]
        self.items += [Item(t, False, kind="off_topic") for t in (
            "quicksort time complexity", "bending moment beam", "First World War causes",
            "photosynthesis in leaves", "stock market crash",
        )]

    def test_every_mode_is_scored_on_the_report_half(self):
        results = evaluate.evaluate(self.searcher, COURSE, self.items)
        self.assertEqual([r.mode for r in results], ["dense", "hybrid", "hybrid+rerank"])
        report = [i for i in self.items if i.half == evaluate.REPORT]
        for r in results:
            self.assertEqual(r.retrieval_questions, sum(i.answerable for i in report))
            self.assertEqual(r.refusal_questions, len(report))
            self.assertGreater(r.recall, 0)
        rerank = results[-1]
        self.assertEqual(rerank.recall, 1.0)
        self.assertIsNotNone(rerank.threshold)

    def test_report_text(self):
        results = evaluate.evaluate(self.searcher, COURSE, self.items)
        text = evaluate.format_report(COURSE, self.items, results, None)
        self.assertIn("| hybrid+rerank | 100%", text)
        self.assertIn("Faithfulness", text)
        self.assertIn("Not graded yet", text)
        self.assertIn("At the app's threshold", text)
        self.assertIn("3 of 4 graded answers were faithful (75%)",
                      evaluate.format_report(COURSE, self.items, results, (3, 4)))

    def test_accuracy_at_the_apps_threshold(self):
        with mock.patch.dict(config.REFUSAL_THRESHOLDS, {RERANKED: 1000.0}):  # refuses everything
            rerank = evaluate.evaluate(self.searcher, COURSE, self.items)[-1]
        report = [i for i in self.items if i.half == evaluate.REPORT]
        self.assertEqual(rerank.app_threshold, 1000.0)
        self.assertEqual(rerank.app_accuracy, sum(not i.answerable for i in report) / len(report))
        self.assertEqual(rerank.app_mistakes, [i.text for i in report if i.answerable])

    def test_answers_for_grading_and_reading_grades(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "grades.csv"
            chat = Chat(self.searcher, COURSE, FakeLLM("A rate [1]."), RERANKED, -100.0)
            count = evaluate.write_answers_for_grading(chat, self.items, path)
            wanted = [i for i in self.items if i.answerable and i.half == evaluate.REPORT]
            self.assertEqual(count, len(wanted))
            with self.assertRaisesRegex(evaluate.EvalFileError, "exists"):
                evaluate.write_answers_for_grading(chat, self.items, path)
            self.assertIsNone(evaluate.read_grades(path))
            with open(path, encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertTrue(rows[0]["answer"].startswith("[answer] A rate [1]."))
            grades = ["Yes", "no", "", "maybe"]
            for number, row in enumerate(rows):
                row["faithful"] = grades[number % len(grades)]
            write(path, evaluate.GRADE_COLUMNS, [[r[c] for c in evaluate.GRADE_COLUMNS] for r in rows])
            given = [grades[n % len(grades)].lower() for n in range(len(rows))]
            expected = (given.count("yes"), sum(g in ("yes", "no") for g in given))
            self.assertEqual(evaluate.read_grades(path), expected if expected[1] else None)


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        courses = self.data / "courses.json"
        courses.write_text(json.dumps({"courses": [{"code": COURSE, "name": "X",
            "drive_folders": ["https://drive.google.com/drive/folders/abc"]}]}), encoding="utf-8")
        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.data)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())
        eval_dir = self.data / "eval"
        write(eval_dir / f"{COURSE}_questions.csv", RETRIEVAL_HEADER,
              [("class A pan diameter", "XY101/evaporation.pdf", "1", "own", "", "")])
        write(eval_dir / f"{COURSE}_answer_questions.csv", ANSWER_HEADER, [
            (f"phi index rainfall rate {n}", "yes", "XY101/infiltration.pdf", "4", "", "", "own", "")
            for n in range(6)] + [(f"quicksort {n}", "no", "", "", "", "", "off_topic", "")
                                  for n in range(6)])

    def run_command(self, *args, llm=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evaluate_chat.main(["run", "--course", *args], searcher=self.searcher, llm=llm)
        return code, out.getvalue(), err.getvalue()

    def test_run_writes_the_report(self):
        code, out, _ = self.run_command(COURSE)
        self.assertEqual(code, 0)
        self.assertIn("hybrid+rerank", out)
        report = (self.data / "reports" / f"{COURSE}_chat_eval.md").read_text(encoding="utf-8")
        self.assertIn("# Doubt chat evaluation: XY101", report)
        self.assertFalse((self.data / "eval" / f"{COURSE}_faithfulness.csv").exists())

    def test_with_llm_answers_are_written_for_grading(self):
        code, out, _ = self.run_command(COURSE, llm=FakeLLM("A rate [1]."))
        self.assertEqual(code, 0)
        self.assertIn("answers to grade", out)
        self.assertTrue((self.data / "eval" / f"{COURSE}_faithfulness.csv").exists())

    def test_student_chats_are_played_with_the_course_facts_and_reported_by_label(self):
        with mock.patch.object(config, "TOPICS_DIR", self.data / "topics"):
            config.TOPICS_DIR.mkdir()
            (config.TOPICS_DIR / f"{COURSE}_published.json").write_text(json.dumps({
                "topics": [{"course_code": COURSE, "topic_id": "t", "name": "Infiltration",
                            "pyq_weight": 1.0, "study_order": 1}], "questions": []}), encoding="utf-8")
            (self.data / "eval" / f"{COURSE}_student_chats.json").write_text(json.dumps({"chats": [[
                {"question": "phi index rainfall rate", "expect": "material"},
                {"question": "and why?", "expect": "answer"}]]}), encoding="utf-8")
            llm = FakeLLM("A rate [1].", rewrite="Why is the phi index a rate?")
            for label in ("before", "after"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    code = evaluate_chat.main(["chats", "--course", COURSE, "--label", label],
                                              searcher=self.searcher, llm=llm)
                self.assertEqual(code, 0)
                self.assertIn(f"{label}: helped 2 of 2", out.getvalue())
        self.assertIn("PrepPath course facts", llm.sent[-1][1])
        asked = len(llm.sent)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):  # a finished run is not asked again
            self.assertEqual(evaluate_chat.main(["chats", "--course", COURSE, "--label", "after"],
                                                searcher=self.searcher, llm=llm), 0)
        self.assertIn("is finished", out.getvalue())
        self.assertEqual(len(llm.sent), asked)
        report = (self.data / "reports" / f"{COURSE}_student_chats.md").read_text(encoding="utf-8")
        self.assertIn("| before | 2 |", report)
        self.assertIn("| after | 2 |", report)

    def test_unknown_course_and_missing_file(self):
        self.assertEqual(self.run_command("NOPE1")[0], 1)
        (self.data / "eval" / f"{COURSE}_answer_questions.csv").unlink()
        code, _, err = self.run_command(COURSE)
        self.assertEqual(code, 1)
        self.assertIn("No question file", err)


if __name__ == "__main__":
    unittest.main()
