"""scripts.mock with stand-ins for Gemini, the local index and Qdrant Cloud."""

import contextlib
import io
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock as patching

from preppath import config
from preppath.mock import blueprint as plan
from preppath.mock import questions as mock
from scripts import mock as command
from tests.lessons.test_lesson import PASSAGES
from tests.mock.test_questions import BLUEPRINT, FakeLLM, numerical, theory, truefalse
from tests.mock.test_questions import TOPIC as INFILTRATION
from preppath.topics.graph import TopicGraph


class Store:
    def __init__(self, *args):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def chunks(self, course):
        return [type("Chunk", (), {"chunk_id": p.chunk_id, "text": p.text})() for p in PASSAGES]


class ScriptTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.patch(config, "MOCK_DIR", Path(folder.name) / "mock")
        self.patch(config, "load_env", lambda *a, **k: None)
        self.patch(command, "_reviewed_graph", lambda course: TopicGraph("XY101", [INFILTRATION], "draft", []))
        self.patch(command, "_cloud_chunk_ids", lambda course: {p.chunk_id for p in PASSAGES})
        self.patch(command, "ChunkStore", Store)
        self.patch(command.tagging, "load_tags", lambda path: [])
        self.patch(command, "topic_passages", lambda *a: PASSAGES)
        self.patch(command, "enough", lambda passages: True)  # the invented passages are short
        self.llm = FakeLLM([truefalse(), numerical(), theory()],
                           [{"question_id": "xy101-endsem-1-endsem-i-truefalse", "chosen": [0], "values": [],
                             "problem": ""},
                            {"question_id": "xy101-endsem-1-endsem-i-numerical", "chosen": [],
                             "values": [5.3, 0.0883], "problem": ""}])
        self.patch(command, "load_llm", lambda: self.llm)
        setup = plan.MockSetup("XY101", [], [], {"infiltration": "endsem"}, ["infiltration"],
                               {"endsem": BLUEPRINT, "midsem": replace(BLUEPRINT, exam_type="midsem", slots=[])})
        self.setup_path = plan.setup_file("XY101")
        plan.save_setup(setup, self.setup_path)

    def patch(self, target, name, value):
        patcher = patching.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = command.main([*args, "--course", "XY101"])
        return code, out.getvalue() + err.getvalue()

    def test_generate_waits_for_the_owners_scope(self):
        code, text = self.run_command("generate", "--exam", "endsem")
        self.assertEqual(code, 1)
        self.assertIn("Accept the scope on the review page first", text)

    def test_generate_writes_solves_and_notes(self):
        plan.save_setup(replace(plan.load_setup(self.setup_path), reviewed=True), self.setup_path)
        code, text = self.run_command("generate", "--exam", "endsem")
        self.assertEqual(code, 0, text)
        self.assertIn("3 questions, 0 with notes", text)
        paper = mock.load(mock.paper_file("XY101", "XY101-endsem-1"))
        self.assertEqual([q["solver"] is not None for q in paper.questions], [True, True, True])
        self.assertEqual(paper.title, "Mock endsem 1")
        self.assertEqual(len(self.llm.prompts), 2)  # one writing call and one solving call for the topic
        code, text = self.run_command("generate", "--exam", "endsem")
        self.assertIn("has no question marked redo", text)
        code, text = self.run_command("generate", "--exam", "midsem")
        self.assertEqual(code, 1)
        self.assertIn("The midsem blueprint has no questions", text)

    def test_check_status_and_publish_without_writing(self):
        plan.save_setup(replace(plan.load_setup(self.setup_path), reviewed=True), self.setup_path)
        self.run_command("generate", "--exam", "endsem")
        path = mock.paper_file("XY101", "XY101-endsem-1")
        paper = mock.load(path)
        paper.questions[1]["parts"][1]["answer"] = 0.883  # an answer changed by hand
        mock.save(paper, path)
        code, text = self.run_command("check")
        self.assertIn("XY101-endsem-1: 2 of 3 questions pass every check", text)
        notes = mock.load(path).questions[1]["notes"]
        self.assertIn("part 2: the calculation gives 0.08833, not the stated answer 0.883", notes)
        self.assertIn("the independent solver gets 0.0883 for part 2, not 0.883", notes)
        code, text = self.run_command("status")
        self.assertIn("XY101-endsem-1: 3 questions are not approved", text)
        code, text = self.run_command("publish")
        self.assertIn("not published  XY101-endsem-1", text)
        approved = mock.load(path)
        mock.save(replace(approved, questions=[dict(q, status=mock.APPROVED) for q in approved.questions]), path)
        code, text = self.run_command("publish")
        self.assertIn("ready          XY101-endsem-1: 3 questions", text)
        self.assertIn("Nothing written.", text)


class PatientTest(unittest.TestCase):
    def test_busy_and_limit_replies_are_tried_again_one_call_at_a_time(self):
        from preppath.chat.llm import LLMError

        class Flaky:
            model = "m"

            def __init__(self, errors):
                self.errors, self.calls = list(errors), 0

            def complete_json(self, *args, **kwargs):
                self.calls += 1
                if self.errors:
                    raise LLMError(self.errors.pop(0))
                return {"ok": True}

        waits = []
        flaky = Flaky(["The AI service failed (error 503). Try again.",
                       "The AI service's free limit is used up for now. Try again in a minute."])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(command.Patient(flaky, sleep=waits.append).complete_json("s", "p", {}), {"ok": True})
        self.assertEqual((flaky.calls, waits), (3, [20, 60]))
        with self.assertRaises(LLMError):  # a refused key is not tried again
            command.Patient(Flaky(["The AI service refused the API key."]), sleep=waits.append).complete_json()
        always = Flaky(["The AI service failed (error 503). Try again."] * 9)
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(LLMError):
            command.Patient(always, sleep=lambda s: None).complete_json()
        self.assertEqual(always.calls, len(config.MOCK_RETRY_WAITS) + 1)


if __name__ == "__main__":
    unittest.main()
