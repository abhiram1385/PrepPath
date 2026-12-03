"""PrepPath against plain Gemini: our measures, the blind sheet and the command (fake models)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.chat import baseline as b
from preppath.chat.chat import ANSWER, ERROR, REFUSAL
from preppath.chat.evaluate import Item, split
from preppath.chat.search import Searcher
from scripts import evaluate_chat
from tests.chat.fakes import COLLECTION, COURSE, FakeLLM, FakeReranker, make_index
from tests.chat.test_evaluate import ANSWER_HEADER, RETRIEVAL_HEADER, write


def row(question="q", answerable=True, prep=ANSWER, plain=ANSWER, prep_text="Ka is one third.",
        plain_text="Ka is about 0.33.", cited=(("F.pdf", 3),), key_points="Ka one third"):
    return b.Compared(question, answerable, key_points, [("F.pdf", [3])],
                      {b.PREPPATH: b.Answer(prep, prep_text, list(cited) if prep == ANSWER else []),
                       b.PLAIN: b.Answer(plain, plain_text)})


class MeasureTest(unittest.TestCase):
    def test_key_points_need_most_of_their_words(self):
        points = "settlement occurs immediately; predominant in coarse-grained soil; theory of elasticity"
        answer = "Elastic settlement occurs immediately after loading, mainly in coarse-grained soils."
        self.assertAlmostEqual(b.key_point_share(points, answer), 1 / 3)
        self.assertIsNone(b.key_point_share(" ; of the", answer))
        self.assertEqual(b.key_point_share("Nc 5.7 for phi 0", "Use Nc = 5.7 when phi = 0."), 1.0)

    def test_summary_per_system(self):
        rows = [row("a"), row("b", prep=REFUSAL), row("c", answerable=False, prep=REFUSAL),
                row("d", answerable=False, plain=ERROR, plain_text="error 500"),
                row("e", cited=(("Other.pdf", 1),), prep_text="nothing useful")]
        prep, plain = b.summarize(rows, b.PREPPATH), b.summarize(rows, b.PLAIN)
        self.assertEqual((prep.refusal_accuracy, prep.wrongly_refused, prep.wrongly_answered), (0.6, ["b"], ["d"]))
        self.assertEqual(prep.right_page, 0.5)  # a cites a right page, e does not
        self.assertEqual((prep.key_points, prep.key_points_all), (0.5, 1 / 3))
        self.assertEqual((plain.errors, plain.refusal_accuracy, plain.wrongly_answered), (1, 0.75, ["c"]))

    def test_report_shows_both_systems_and_mistakes(self):
        text = b.format_report("XY101", [row("a"), row("c", answerable=False)], None)
        self.assertIn("| PrepPath | 50% |", text)
        self.assertIn("no access to the pages", text)
        self.assertIn("Answered, but not in the material: c", text)
        self.assertIn("Not graded yet", text)


class AnswerTest(unittest.TestCase):
    def test_plain_gemini_gets_no_passages_and_may_decline(self):
        llm = FakeLLM(rewrite="I cannot answer this: not part of the course.")
        answer = b.plain_answer(llm, "XY101", "Hydrology", "What is <b>Python</b>?")
        self.assertEqual(answer.kind, REFUSAL)
        system, prompt = llm.sent[0]
        self.assertIn("XY101 (Hydrology)", system)
        self.assertEqual(prompt, "<question>\nWhat is ‹b›Python‹/b›?\n</question>")
        self.assertEqual(b.plain_answer(FakeLLM(rewrite="Ka = 1/3."), "X", "Y", "q").kind, ANSWER)
        self.assertEqual(b.plain_answer(FakeLLM(fail=True), "X", "Y", "q").kind, ERROR)

    def test_busy_service_is_asked_again(self):
        replies = [b.Answer(ERROR, "The AI service failed (error 503)."), b.Answer(ANSWER, "ok")]
        waits = []
        answer = b.with_retries(lambda: replies.pop(0), sleep=waits.append, say=lambda _: None)
        self.assertEqual((answer.text, waits), ("ok", [config.COMPARE_RETRY_WAITS[0]]))
        other = b.with_retries(lambda: b.Answer(ERROR, "The API key is not valid."), sleep=waits.append,
                               say=lambda _: None)
        self.assertEqual((other.kind, len(waits)), (ERROR, 1))

    def test_only_the_report_half_of_the_answer_set_is_asked(self):
        texts = [f"question {n}" for n in range(12)]
        items = [Item(t, True, retrieval_only=n < 4) for n, t in enumerate(texts)]
        chosen = b.questions(items)
        self.assertTrue(all(split(i.text) == "report" and not i.retrieval_only for i in chosen))


class BlindTest(unittest.TestCase):
    def test_sheet_hides_who_wrote_what(self):
        rows = [row(f"q{n}", prep_text=f"P{n} answer [1][2].", plain_text=f"G{n} answer.\n\nSources: Das")
                for n in range(14)] + [row("refused", prep=REFUSAL), row("not", answerable=False)]
        sheet, key = b.blind_sheet(rows, seed="XY101")
        self.assertEqual(len(sheet), config.BLIND_PAIRS)
        self.assertEqual(b.blind_sheet(rows, seed="XY101"), (sheet, key))  # the same every time
        self.assertNotIn("refused", key)
        self.assertEqual(set(key.values()), {b.PREPPATH, b.PLAIN})
        for line in sheet:
            for answer in (line["answer_a"], line["answer_b"]):
                self.assertNotIn("[1]", answer)
                self.assertNotIn("Sources", answer)
            first = key[line["question"]]
            self.assertEqual(line["answer_a"][0], "P" if first == b.PREPPATH else "G")

    def test_grades_are_saved_and_scored_and_never_overwritten(self):
        rows = [row(f"q{n}") for n in range(3)]
        sheet, key = b.blind_sheet(rows, seed="s")
        with tempfile.TemporaryDirectory() as folder:
            sheet_path, key_path = Path(folder, "blind.csv"), Path(folder, "key.json")
            b.write_blind(sheet, key, sheet_path, key_path)
            with self.assertRaises(FileExistsError):
                b.write_blind(sheet, key, sheet_path, key_path)
            for line, grades in zip(sheet, (("right", "wrong"), ("partly", "right"))):
                b.save_blind_grade(sheet_path, line["question"], *grades)
            with self.assertRaises(ValueError):
                b.save_blind_grade(sheet_path, sheet[2]["question"], "good", "right")
            scores = b.blind_scores(b.read_blind(sheet_path), key)
        self.assertEqual(sum(n for _, n, _ in scores.values()), 4)
        total = sum(mean * n for mean, n, _ in scores.values())
        self.assertAlmostEqual(total, 1 + 0 + 0.5 + 1)


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        courses = self.data / "courses.json"
        courses.write_text(json.dumps({"courses": [{"code": COURSE, "name": "Hydrology",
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
            (f"phi index rainfall rate runoff {n}", "yes", "XY101/infiltration.pdf", "4", "",
             "rainfall rate; becomes runoff", "own", "") for n in range(8)]
            + [(f"quicksort {n}", "no", "", "", "", "", "off_topic", "") for n in range(8)])

    def compare(self, *extra, llm):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evaluate_chat.main(["compare", "--course", COURSE, *extra], searcher=self.searcher, llm=llm)
        return code, out.getvalue(), err.getvalue()

    def test_compare_writes_answers_sheet_and_report_then_reuses_them(self):
        llm = FakeLLM(answer="The rainfall rate above which rainfall becomes runoff [1].",
                      rewrite="I cannot answer this: no course data.")
        code, out, err = self.compare(llm=llm)
        self.assertEqual(code, 0, err)
        files = evaluate_chat.comparison_files(COURSE, self.data)
        for name in ("answers", "sheet", "key", "report"):
            self.assertTrue(files[name].exists(), name)
        report = files["report"].read_text(encoding="utf-8")
        self.assertIn("# PrepPath and plain Gemini: XY101", report)
        self.assertIn("| Plain Gemini |", report)
        calls = len(llm.sent)
        code, out, _ = self.compare(llm=llm)  # reuses the saved answers: no new calls
        self.assertEqual((code, len(llm.sent)), (0, calls))
        self.assertIn("Using the saved answers", out)

    def test_unknown_course(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evaluate_chat.main(["compare", "--course", "NOPE1"], searcher=self.searcher, llm=FakeLLM())
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
