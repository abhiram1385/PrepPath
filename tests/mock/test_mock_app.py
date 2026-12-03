"""The mock paper review page, run with Streamlit's test runner on an invented course."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock as patching

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.mock import blueprint as plan
from preppath.mock import questions as mock
from preppath.topics import graph
from tests.lessons.test_lesson import PASSAGES
from tests.mock.test_blueprint import GRAPH
from tests.mock.test_questions import BLUEPRINT, TOPIC, FakeLLM, numerical, theory, truefalse

APP = str(config.ROOT / "scripts" / "mock_app.py")


class MockAppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        graph.save(GRAPH, data / "topics" / "XY101.json")
        for name, value in (("DATA_DIR", data), ("TOPICS_DIR", data / "topics"), ("MOCK_DIR", data / "mock")):
            patcher = patching.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        headers = [plan.PaperHeader("e1", "endsem", "2025", "P.pdf", "I", 4, 30, True, False),
                   plan.PaperHeader("m1", "midsem", "2025", "M.pdf", "", 10, 60, False, True)]
        seen = [plan.ObservedQuestion("e1", "endsem", "i", plan.TRUEFALSE, 0.5, ["floods"]),
                plan.ObservedQuestion("e1", "endsem", "ii", plan.OPTIONS, 3.5, ["routing"]),
                plan.ObservedQuestion("m1", "midsem", "1", plan.NUMERICAL, 10, ["rain"])]
        scope = plan.draft_scope(GRAPH, seen)
        setup = plan.MockSetup("XY101", headers, seen, scope, ["cycle", "rain", "floods", "routing", "wells"], {})
        self.setup_path = plan.setup_file("XY101")
        plan.save_setup(setup.rebuilt(GRAPH), self.setup_path)
        llm = FakeLLM([truefalse(), numerical(), theory()],
                      [{"question_id": "xy101-endsem-1-endsem-i-numerical", "chosen": [], "values": [5.3, 0.5],
                        "problem": ""}])
        paper = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                              {"infiltration": PASSAGES}, llm)
        solved = mock.solve(paper.questions, PASSAGES, llm)
        for q in paper.questions:
            q["solver"] = solved.get(q["question_id"], {})
            q["notes"] += mock.agreement(q, q["solver"])
        self.paper_path = mock.paper_file("XY101", "XY101-endsem-1")
        mock.save(paper, self.paper_path)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.ok(app)
        return app

    def ok(self, app):
        self.assertEqual(len(app.exception), 0, app.exception)

    def text(self, app):
        return " ".join(m.value for m in app.markdown)

    def test_scope_is_shown_and_accepted(self):
        app = self.start()
        self.assertIn("A draft from the past papers: not accepted yet.", [c.value for c in app.caption])
        self.assertEqual(app.selectbox(key="scope-floods").value, "endsem")
        self.assertIn("Floods (endsem 0.5 marks)", app.selectbox(key="scope-floods").label)
        self.assertIn("Rain gauges (in no past paper; no material)", app.selectbox(key="scope-gauges").label)
        self.assertIn("**Mock endsem**: 4 marks, 30 min", self.text(app))
        app.selectbox(key="scope-wells").set_value(plan.NOT_IN_MOCK)
        next(b for b in app.button if b.label.startswith("Accept the scope")).click().run()
        self.ok(app)
        saved = plan.load_setup(self.setup_path)
        self.assertTrue(saved.reviewed)
        self.assertEqual(saved.scope["wells"], plan.NOT_IN_MOCK)
        self.assertNotIn("wells", {s.topic_id for b in saved.blueprints.values() for s in b.slots})
        self.assertIn("Scope accepted", app.success[0].value)

    def test_questions_with_answers_calculator_solver_and_decisions(self):
        app = self.start()
        app.radio(key="step").set_value("Questions").run()
        self.ok(app)
        text = self.text(app)
        self.assertIn("✓ TRUE", text)
        self.assertIn("our calculator gives 5.3 · independent solver: 5.3", text)
        self.assertIn("independent solver: 0.5", text)
        self.assertIn("**Model answer:** The soil fills, so the rate falls to fc.", text)
        self.assertIn("Check: the independent solver gets 0.5 for part 2, not 0.0883", [w.value for w in app.warning])
        self.assertIn("3 questions are not approved", " ".join(c.value for c in app.caption))
        ids = [q["question_id"] for q in mock.load(self.paper_path).questions]
        app.radio(key=f"status-{ids[0]}").set_value(mock.APPROVED)
        app.radio(key=f"status-{ids[1]}").set_value(mock.REDO)
        next(b for b in app.button if b.label == "Save and next section").click().run()
        self.ok(app)
        self.assertIn("a redo needs a note", app.error[0].value)
        app.text_input(key=f"note-{ids[1]}").input("Part 2 is wrong: recheck the units.")
        next(b for b in app.button if b.label == "Save and next section").click().run()
        self.ok(app)
        saved = mock.load(self.paper_path).questions
        self.assertEqual([(q["status"], q["review_note"]) for q in saved],
                         [("approved", ""), ("redo", "Part 2 is wrong: recheck the units."), ("unreviewed", "")])

    def test_nothing_yet(self):
        self.paper_path.unlink()
        app = self.start()
        app.radio(key="step").set_value("Questions").run()
        self.assertIn("No mock paper yet", app.info[0].value)
        self.setup_path.unlink()
        self.assertIn("No blueprint yet", self.start().info[0].value)


if __name__ == "__main__":
    unittest.main()
