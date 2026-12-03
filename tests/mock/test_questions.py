"""Mock questions: our checks, writing with a stand-in LLM, and the independent solve."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from preppath.mock import questions as mock
from preppath.mock.blueprint import NUMERICAL, OPTIONS, THEORY, TRUEFALSE, Blueprint, Section, Slot
from preppath.topics.graph import Topic
from tests.lessons.test_lesson import PASSAGES

TOPIC = Topic("infiltration", "Infiltration <rate>", "U", "How water enters soil")


def slot(kind, marks=1.0, parts=1, multiple=False, negative=False, slot_id=None, topic="infiltration"):
    return Slot(slot_id or f"endsem-i-{kind}", "Part I", kind, marks, parts, multiple, negative, topic)


def truefalse(**changes):
    item = {"slot_id": "endsem-i-truefalse", "kind": TRUEFALSE,
            "text": "In Horton's equation, fc is the final rate.", "options": ["TRUE", "FALSE"], "correct": [0],
            "parts": [], "model_answer": "", "marking_points": [], "hint": "Look at what f tends to.",
            "solution": "TRUE: f tends to fc.", "cites": [1]}
    return {**item, **changes}


def options(**changes):
    item = {"slot_id": "endsem-i-options", "kind": OPTIONS, "text": "Which describe fc in Horton's equation?",
            "options": ["The final rate", "The initial rate", "The decay constant", "The rainfall"],
            "correct": [0], "parts": [], "model_answer": "", "marking_points": [],
            "hint": "Let t grow large.", "solution": "fc is the final rate.", "cites": [1]}
    return {**item, **changes}


def numerical(**changes):
    item = {"slot_id": "endsem-i-numerical", "kind": NUMERICAL,
            "text": "A soil has f0 = 6.5 cm/h and fc = 1.2 cm/h.", "options": [], "correct": [],
            "parts": [{"text": "Find f0 - fc in cm/h.", "expression": "6.5 - 1.2", "answer": 5.3, "unit": "cm/h"},
                      {"text": "Give that difference in cm/min.", "expression": "5.3 / 60", "answer": 0.0883,
                       "unit": "cm/min"}],
            "model_answer": "", "marking_points": [], "hint": "Subtract the rates first.",
            "solution": "5.3 cm/h, then 0.0883 cm/min.", "cites": [1, 2]}
    return {**item, **changes}


def theory(**changes):
    item = {"slot_id": "endsem-i-theory", "kind": THEORY, "text": "Explain why infiltration falls during a storm.",
            "options": [], "correct": [], "parts": [], "model_answer": "The soil fills, so the rate falls to fc.",
            "marking_points": ["soil moisture rises", "rate tends to fc"], "hint": "Think of a filling sponge.",
            "solution": "The rate falls from f0 to fc as the soil fills.", "cites": [1]}
    return {**item, **changes}


class PartMarksTest(unittest.TestCase):
    def test_marks_shared_in_half_marks(self):
        self.assertEqual(mock.part_marks(10, 3), [3.0, 3.0, 4.0])
        self.assertEqual(mock.part_marks(5, 2), [2.5, 2.5])
        self.assertEqual(mock.part_marks(7, 2), [3.5, 3.5])
        self.assertEqual(mock.part_marks(3, 1), [3])


class CheckTest(unittest.TestCase):
    def test_good_questions_pass(self):
        self.assertEqual(mock.check(truefalse(), slot(TRUEFALSE), PASSAGES), [])
        self.assertEqual(mock.check(options(), slot(OPTIONS), PASSAGES), [])
        self.assertEqual(mock.check(numerical(), slot(NUMERICAL, 5, 2), PASSAGES), [])  # 5.3 is part 1's answer
        self.assertEqual(mock.check(theory(), slot(THEORY, 2), PASSAGES), [])

    def test_objective_problems(self):
        self.assertIn("more than one correct option, but the paper has one per question",
                      mock.check(options(correct=[0, 1]), slot(OPTIONS), PASSAGES))
        self.assertEqual(mock.check(options(correct=[0, 1]), slot(OPTIONS, multiple=True), PASSAGES), [])
        self.assertIn("every option is correct",
                      mock.check(options(correct=[0, 1, 2, 3]), slot(OPTIONS, multiple=True), PASSAGES))
        self.assertIn("no valid correct option", mock.check(options(correct=[7]), slot(OPTIONS), PASSAGES))
        self.assertIn("no valid correct option", mock.check(options(correct=[]), slot(OPTIONS), PASSAGES))
        self.assertIn("the hint gives a correct option away",
                      mock.check(options(hint="It is the final rate."), slot(OPTIONS), PASSAGES))
        self.assertIn("the options are not TRUE and FALSE",
                      mock.check(truefalse(options=["Yes", "No"]), slot(TRUEFALSE), PASSAGES))
        self.assertIn("written as 'options', the slot asks for 'truefalse'",
                      mock.check(options(), slot(TRUEFALSE), PASSAGES))
        self.assertIn("no citation", mock.check(truefalse(cites=[]), slot(TRUEFALSE), PASSAGES))
        self.assertIn("cites passages that do not exist (9)",
                      mock.check(truefalse(cites=[1, 9]), slot(TRUEFALSE), PASSAGES))

    def test_numbers_of_true_and_false_statements(self):
        made_up = "Horton's fc is 37.5 cm/h."
        self.assertIn("37.5 not found in the cited passages",
                      mock.check(truefalse(text=made_up), slot(TRUEFALSE), PASSAGES))
        # a false statement may change a number on purpose
        self.assertEqual(mock.check(truefalse(text=made_up, correct=[1]), slot(TRUEFALSE), PASSAGES), [])

    def test_numerical_problems(self):
        notes = mock.check(numerical(), slot(NUMERICAL, 10, 3), PASSAGES)
        self.assertIn("2 parts, the slot asks for 3", notes)
        wrong = numerical()
        wrong["parts"][1] = {**wrong["parts"][1], "answer": 0.883}
        self.assertIn("part 2: the calculation gives 0.08833, not the stated answer 0.883",
                      mock.check(wrong, slot(NUMERICAL, 5, 2), PASSAGES))
        unseen = numerical()
        unseen["parts"][0] = {**unseen["parts"][0], "expression": "7.25 - 1.2", "answer": 6.05}
        self.assertIn("part 1: the calculation uses 7.25, which the question does not give",
                      mock.check(unseen, slot(NUMERICAL, 5, 2), PASSAGES))
        code = numerical()
        code["parts"][0] = {**code["parts"][0], "expression": "__import__('os')"}
        self.assertTrue(any(n.startswith("part 1: the calculation could not be checked")
                            for n in mock.check(code, slot(NUMERICAL, 5, 2), PASSAGES)))
        self.assertIn("the hint gives the answer to part 2 away",
                      mock.check(numerical(hint="It comes to 0.0883."), slot(NUMERICAL, 5, 2), PASSAGES))
        no_unit = numerical()
        no_unit["parts"][1] = {**no_unit["parts"][1], "unit": ""}
        self.assertIn("part 2: no unit (fine only if the answer has none)", mock.check(no_unit, slot(NUMERICAL, 5, 2), PASSAGES))
        one = {**numerical(), "parts": [{"text": "", "expression": "2 * 3.14159 * 6.5", "answer": 40.84, "unit": ""}]}
        self.assertEqual(mock.check(one, slot(NUMERICAL, 2, 1), PASSAGES), ["no unit (fine only if the answer has none)"])

    def test_theory_problems(self):
        self.assertIn("no model answer", mock.check(theory(model_answer=""), slot(THEORY), PASSAGES))
        self.assertIn("1 marking points (2 to 6 expected)",
                      mock.check(theory(marking_points=["one"]), slot(THEORY), PASSAGES))


class FakeLLM:
    model = "fake-model"

    def __init__(self, written, solved=None):
        self.written, self.solved, self.prompts = written, solved or [], []

    def complete_json(self, system, prompt, schema, max_output_tokens):
        self.prompts.append(prompt)
        if "careful student" in system:
            return {"answers": self.solved}
        return {"questions": self.written}


SLOTS = [slot(TRUEFALSE, 0.5, negative=True), slot(NUMERICAL, 5, 2), slot(THEORY, 2)]
BLUEPRINT = Blueprint("XY101", "endsem", [Section("Part I", 7.5, 30, True, False, "endsem 2025 Part I", 7.5)],
                      SLOTS, {"infiltration": 7.5}, ["endsem 2025 Part I"], "Only 1 paper.")


class GenerateTest(unittest.TestCase):
    def test_writes_each_slot_with_checks_and_marks(self):
        llm = FakeLLM([truefalse(), numerical(), theory(), options(slot_id="not-a-slot")])
        paper = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                              {"infiltration": PASSAGES}, llm)
        self.assertEqual([q["question_id"] for q in paper.questions],
                         ["xy101-endsem-1-endsem-i-truefalse", "xy101-endsem-1-endsem-i-numerical",
                          "xy101-endsem-1-endsem-i-theory"])
        self.assertEqual([q["notes"] for q in paper.questions], [[], [], []])
        tf, num, _ = paper.questions
        self.assertTrue(tf["negative"])
        self.assertEqual([p["marks"] for p in num["parts"]], [2.5, 2.5])
        self.assertEqual(tf["status"], mock.UNREVIEWED)
        self.assertIn("slot_id endsem-i-truefalse: truefalse, 0.5 marks: TRUE/FALSE statement (the paper has "
                      "negative marking)", llm.prompts[0])
        self.assertIn("Infiltration ‹rate›", llm.prompts[0])
        self.assertNotIn("text", paper.passages["infiltration"][0])  # passage text is not saved

    def test_missing_slots_and_topics_are_noted(self):
        paper = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                              {"infiltration": PASSAGES}, FakeLLM([truefalse()]))
        self.assertIn("endsem-i-numerical: the model wrote no question for this slot", paper.notes)
        paper = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                              {"infiltration": []}, FakeLLM([]))
        self.assertIn("infiltration: no passages, so 3 slots are empty", paper.notes)

    def test_redo_writes_only_what_the_owner_asked(self):
        first = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                              {"infiltration": PASSAGES}, FakeLLM([truefalse(), numerical(), theory()]))
        marked = [dict(q, status=mock.REDO, review_note="Make it harder.") if q["kind"] == THEORY
                  else dict(q, status=mock.APPROVED) for q in first.questions]
        earlier = replace(first, questions=marked)
        llm = FakeLLM([theory(text="Compare f0 and fc.")])
        again = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                              {"infiltration": PASSAGES}, llm, earlier)
        self.assertIn("Make it harder.", llm.prompts[0])
        self.assertNotIn("truefalse", llm.prompts[0].split("Slots:")[1].split("<passages>")[0])
        self.assertEqual([q["status"] for q in again.questions], [mock.APPROVED, mock.APPROVED, mock.UNREVIEWED])
        self.assertEqual(again.questions[2]["text"], "Compare f0 and fc.")

    def test_saved_and_loaded(self):
        paper = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                              {"infiltration": PASSAGES}, FakeLLM([truefalse()]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "p.json"
            mock.save(paper, path)
            self.assertEqual(mock.load(path), paper)


class SolveTest(unittest.TestCase):
    def setUp(self):
        self.paper = mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                                   {"infiltration": PASSAGES}, FakeLLM([truefalse(), numerical(), theory()]))
        self.tf, self.num, self.theory = self.paper.questions

    def test_the_solver_never_sees_the_answers(self):
        llm = FakeLLM([], [{"question_id": self.tf["question_id"], "chosen": [0], "values": [], "problem": ""}])
        solved = mock.solve(self.paper.questions, PASSAGES, llm)
        prompt = llm.prompts[0]
        self.assertNotIn("5.3", prompt.split("<passages>")[0])
        self.assertNotIn("0.0883", prompt)
        self.assertNotIn(self.theory["question_id"], prompt)  # theory is self-marked, not solved
        self.assertIn("option 1: FALSE", prompt)
        self.assertEqual(list(solved), [self.tf["question_id"]])

    def test_agreement(self):
        self.assertEqual(mock.agreement(self.tf, {"chosen": [0], "values": [], "problem": ""}), [])
        self.assertEqual(mock.agreement(self.tf, {"chosen": [1], "values": [], "problem": ""}),
                         ["the independent solver chose FALSE"])
        self.assertEqual(mock.agreement(self.num, {"chosen": [], "values": [5.31, 0.0884], "problem": ""}), [])
        self.assertEqual(mock.agreement(self.num, {"chosen": [], "values": [5.3], "problem": ""}),
                         ["the independent solver gave no value for part 2"])
        self.assertEqual(mock.agreement(self.num, {"chosen": [], "values": [53, 0.0883], "problem": "unclear units"}),
                         ["the independent solver says: unclear units",
                          "the independent solver gets 53 for part 1, not 5.3"])
        self.assertEqual(mock.agreement(self.num, None), ["the independent solver gave no answer"])
        self.assertEqual(mock.agreement(self.theory, None), [])


if __name__ == "__main__":
    unittest.main()
