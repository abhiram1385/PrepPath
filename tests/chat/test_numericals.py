"""The numericals check (preppath/chat/numericals.py): numbers, matching, resuming, the command."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.chat import numericals as n
from preppath.chat.chat import ANSWER, ERROR, GENERAL, Reply
from preppath.chat.search import Searcher
from scripts import evaluate_chat
from tests.chat.fakes import COLLECTION, COURSE, FakeLLM, FakeReranker, make_index

LIMIT = "The AI service's free limit is used up for now. Try again in a minute."


def question(qid, answer=0.335, text=None):
    return {"question_id": qid, "topic": "t", "text": text or f"question {qid}", "answer": answer, "unit": "m"}


class StandInChat:
    """Answers from a list of replies, one per call, counting as a model would."""

    def __init__(self, counter, replies):
        self.counter, self.replies, self.asked = counter, list(replies), []

    def reply(self, text):
        self.asked.append(text)
        self.counter.complete("s", "p")
        reply = self.replies.pop(0)
        return reply if isinstance(reply, Reply) else Reply(ANSWER, reply, [])


class Model:
    def complete(self, system, prompt):
        return ""


class NumbersTest(unittest.TestCase):
    def test_decimals_commas_powers_and_percentages(self):
        self.assertEqual(n.numbers_in("Q = 1,250.5 m3/s and 3.2e-4 and 2 × 10^-3"), [1250.5, 3.2e-4, 2e-3])
        self.assertEqual(n.numbers_in("risk 33.5 %"), [33.5, 0.335])
        self.assertEqual(n.numbers_in("−4.5 degrees"), [-4.5])

    def test_powers_of_units_are_not_numbers(self):
        self.assertEqual(n.numbers_in(r"Q = 120 m^3/s, S = 22.56 \text{ million-m}^3, h^{1.5}, 2 cm2"), [120, 22.56, 2])

    def test_fractions_count_as_their_value(self):
        self.assertEqual(n.numbers_in("The angular distortion limit is 1/500 [1]."), [1, 500, 0.002])
        self.assertTrue(n.check("The limit is 1/500 [1].", 0.002)["final_right"])
        self.assertEqual(n.numbers_in("K = 5.0 / 2.5 cm/s"), [5.0, 2.5, 2.0])
        self.assertEqual(n.numbers_in("2.5 m3/s and 1/0"), [2.5, 1, 0])

    def test_rescore_reads_saved_answers_again(self):
        rows = {"a": {**question("a", 120), "kind": ANSWER, "reply": "Q = 120 m^3/s", "right": False,
                      "final_right": False, "numbers": []}}
        self.assertTrue(n.rescore(rows)["a"]["final_right"])

    def test_citation_marks_are_not_numbers(self):
        self.assertEqual(n.numbers_in("From the table [2], [3, 4] it is 7.1."), [7.1])

    def test_right_and_final_right(self):
        found = n.check("Step 1 gives 0.04. So the risk is 0.335 [1].", 0.335)
        self.assertEqual((found["right"], found["final_right"]), (True, True))
        found = n.check("The risk is 0.335, so the safety is 0.665.", 0.335)
        self.assertEqual((found["right"], found["final_right"]), (True, False))
        self.assertTrue(n.check("The risk is 33.5%.", 0.335)["final_right"])
        self.assertTrue(n.check("about 0.34", 0.335)["right"])  # within 2 %
        self.assertFalse(n.check("about 0.40", 0.335)["right"])

    def test_beyond_the_material_is_left_out(self):
        text = "The answer is 12.0 [1].\n\nBeyond your course material: in practice 0.335 is used."
        self.assertFalse(n.check(text, 0.335)["right"])


class RunTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "r.json"
        self.counter = n.CountingLLM(Model())
        self.sleeps = []

    def run_with(self, replies, questions, **extra):
        chat = StandInChat(self.counter, replies)
        times = iter(range(0, 1000, 2))
        result = n.run(chat, self.counter, questions, self.path, pause=5, limit_waits=(60,),
                       sleep=self.sleeps.append, clock=lambda: next(times), progress=lambda _: None, **extra)
        return chat, result

    def test_each_answer_is_saved_with_calls_and_time(self):
        _, (asked, stopped) = self.run_with(["It is 0.335 [1].", Reply(GENERAL, "It is 9.", [])],
                                            [question("a"), question("b")])
        self.assertEqual((asked, stopped), (2, False))
        rows = n.load_results(self.path)
        self.assertTrue(rows["a"]["right"])
        self.assertFalse(rows["b"]["right"])
        self.assertEqual((rows["a"]["calls"], rows["a"]["seconds"]), (1, 2))
        self.assertEqual(self.sleeps, [5])  # a pause between questions only
        s = n.summary(rows)
        self.assertEqual((s["answered"], s["right"], s["calls"], s["seconds"]), (2, 1, 1, 2))

    def test_the_limit_is_waited_out_once_then_the_run_stops_and_goes_on_later(self):
        busy = Reply(ERROR, LIMIT, [])
        chat, (asked, stopped) = self.run_with(["0.335", busy, busy], [question("a"), question("b"), question("c")])
        self.assertEqual((asked, stopped), (2, True))
        self.assertEqual(chat.asked, ["question a", "question b", "question b"])
        self.assertEqual(self.sleeps, [5, 60])
        self.assertEqual(n.load_results(self.path)["b"]["kind"], ERROR)
        chat, (asked, stopped) = self.run_with(["0.335", "0.335"], [question("a"), question("b"), question("c")])
        self.assertEqual((asked, stopped, chat.asked), (2, False, ["question b", "question c"]))
        self.assertEqual(n.summary(n.load_results(self.path))["right"], 3)

    def test_a_per_minute_limit_passes_after_a_wait(self):
        chat, (asked, stopped) = self.run_with([Reply(ERROR, LIMIT, []), "0.335"], [question("a")])
        self.assertEqual((asked, stopped, self.sleeps), (1, False, [60]))
        self.assertTrue(n.load_results(self.path)["a"]["right"])

    def test_other_errors_are_kept_and_asked_again_next_time(self):
        _, (asked, stopped) = self.run_with([Reply(ERROR, "The AI service is busy.", []), "0.335"],
                                            [question("a"), question("b")])
        self.assertEqual((asked, stopped), (2, False))
        self.assertEqual(n.summary(n.load_results(self.path))["errors"], 1)

    def test_report_lists_runs_side_by_side_and_the_misses(self):
        self.run_with(["0.335", "It is 0.9 m."], [question("a"), question("b")])
        rows = n.load_results(self.path)
        report = n.format_report("XY101", {"before": rows, "after": rows})
        self.assertIn("| before | 2 of 2 | 1 (50%) |", report)
        self.assertIn("| after |", report)
        self.assertIn("- b: expected 0.335 m; last numbers 0.9", report)


class LoadTest(unittest.TestCase):
    def test_only_generated_numericals_with_an_answer(self):
        folder = Path(tempfile.mkdtemp())
        rows = [
            {"question_id": "q2", "source": "generated", "type": "numerical", "topic_ids": ["t1"],
             "text": "Find Q.", "answer": 12.5, "unit": "m3/s"},
            {"question_id": "q1", "source": "generated", "type": "conceptual", "text": "Why?", "answer": None},
            {"question_id": "q3", "source": "pyq", "type": "numerical", "text": "Paper", "answer": 1.0},
            {"question_id": "q4", "source": "generated", "type": "numerical", "text": "No answer", "answer": None},
        ]
        (folder / f"{COURSE}_published.json").write_text(json.dumps(rows), encoding="utf-8")
        self.assertEqual(n.load_questions(COURSE, folder),
                         [{"question_id": "q2", "topic": "t1", "text": "Find Q.", "answer": 12.5, "unit": "m3/s"}])
        self.assertEqual(n.load_questions("NOPE1", folder), [])


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        courses = self.data / "courses.json"
        courses.write_text(json.dumps({"courses": [{"code": COURSE, "name": "Hydrology",
            "drive_folders": ["https://drive.google.com/drive/folders/abc"]}]}), encoding="utf-8")
        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.data), ("EVAL_PAUSE_SECONDS", 0)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client, embedder = make_index()
        self.addCleanup(self.client.close)
        self.searcher = Searcher(self.client, COLLECTION, embedder, FakeReranker())

    def numericals(self, course=COURSE, label="before"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evaluate_chat.main(["numericals", "--course", course, "--label", label],
                                      searcher=self.searcher, llm=FakeLLM(answer="The rate is 1220 mm [1]."))
        return code, out.getvalue(), err.getvalue()

    def test_runs_saves_and_reports(self):
        practice = self.data / "practice"
        practice.mkdir()
        (practice / f"{COURSE}_published.json").write_text(json.dumps([
            {"question_id": "q1", "source": "generated", "type": "numerical", "topic_ids": ["t"],
             "text": "Class A pan diameter in mm?", "answer": 1220, "unit": "mm"}]), encoding="utf-8")
        code, out, err = self.numericals()
        self.assertEqual(code, 0, err)
        self.assertIn("before: right 1 of 1", out)
        self.assertTrue((self.data / "eval" / f"{COURSE}_numericals_before.json").exists())
        report = (self.data / "reports" / f"{COURSE}_numericals.md").read_text(encoding="utf-8")
        self.assertIn("| before | 1 of 1 | 1 (100%) |", report)

    def test_the_agent_switch_reaches_the_chat(self):
        from tests.chat.fakes import FakeAgentLLM
        practice = self.data / "practice"
        practice.mkdir()
        (practice / f"{COURSE}_published.json").write_text(json.dumps([
            {"question_id": "q1", "source": "generated", "type": "numerical", "topic_ids": ["t"],
             "text": "Class A pan diameter in mm?", "answer": 1220, "unit": "mm"}]), encoding="utf-8")
        model = FakeAgentLLM([[("calculate", {"expression": "1000 + 220"})], "It is 1220 mm [1]."])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evaluate_chat.main(["numericals", "--course", COURSE, "--label", "agent", "--agent"],
                                      searcher=self.searcher, llm=model)
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("agent: right 1 of 1", out.getvalue())
        row = n.load_results(self.data / "eval" / f"{COURSE}_numericals_agent.json")["q1"]
        self.assertEqual((row["calls"], row["steps"]), (2, ["Calculated: 1000 + 220 = 1220"]))

    def test_no_questions_or_unknown_course(self):
        self.assertEqual(self.numericals()[0], 1)
        self.assertEqual(self.numericals(course="NOPE1")[0], 1)


if __name__ == "__main__":
    unittest.main()
