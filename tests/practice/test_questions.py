import tempfile
import unittest
from pathlib import Path

from preppath.practice import questions as practice
from preppath.topics.graph import Topic
from tests.lessons.test_lesson import PASSAGES

TOPIC = Topic("infiltration", "Infiltration <rate>", "U", "How water enters soil")


def mcq(**changes):
    item = {"kind": "mcq", "quick": True, "text": "What is fc in Horton's equation?",
            "options": ["The final rate", "The initial rate", "The decay constant", "The rainfall"],
            "correct": 0, "expression": "", "answer": 0, "unit": "",
            "hint": "Look at what f tends to.", "next_step": "Let t grow large.",
            "solution": "fc is the final rate.", "cites": [1]}
    return {**item, **changes}


def numerical(**changes):
    item = {"kind": "numerical", "quick": False,
            "text": "With f0 = 6.5 cm/h and fc = 1.2 cm/h, find f0 - fc in cm/h over 2 hours (in cm/min).",
            "options": [], "correct": -1, "expression": "(6.5 - 1.2) / 60", "answer": 0.0883,
            "unit": "cm/min", "hint": "Subtract the rates.", "next_step": "6.5 - 1.2 gives the difference.",
            "solution": "(6.5 - 1.2) / 60 = 0.0883 cm/min", "cites": [1, 2]}
    return {**item, **changes}


class CheckTest(unittest.TestCase):
    def test_good_questions_pass(self):
        self.assertEqual(practice.check_question(mcq(), PASSAGES), [])
        self.assertEqual(practice.check_question(numerical(), PASSAGES), [])  # 60 is a unit factor

    def test_multiple_choice_problems(self):
        self.assertIn("no valid correct option", practice.check_question(mcq(correct=4), PASSAGES))
        self.assertIn("two options are the same",
                      practice.check_question(mcq(options=["A", "a", "B"]), PASSAGES))
        self.assertIn("2 options (3 to 5 expected)", practice.check_question(mcq(options=["A", "B"]), PASSAGES))
        self.assertIn("the hint or next step gives the correct option away",
                      practice.check_question(mcq(hint="It is the final rate."), PASSAGES))
        self.assertIn("37.5 not found in the cited passages",
                      practice.check_question(mcq(text="Is fc 37.5 cm/h?"), PASSAGES))
        self.assertIn("no citation", practice.check_question(mcq(cites=[]), PASSAGES))

    def test_allowed_numbers(self):
        made_up_wrong_option = mcq(options=["The final rate", "37.5 cm/h", "The decay constant", "Rain"])
        self.assertEqual(practice.check_question(made_up_wrong_option, PASSAGES), [])
        constant = numerical(text="With f0 = 6.5 cm/h, find f0 - fc in cm/min.",
                             expression="(6.5 - 1.2) / 60")  # fc = 1.2 is in the cited tutorial [2]
        self.assertEqual(practice.check_question(constant, PASSAGES), [])
        repeats_given = numerical(text="Stations get 120, 150 and 180 mm. Find the mean in mm.",
                                  expression="(120 + 150 + 180) / 3", answer=150, unit="mm",
                                  hint="Add 120, 150 and 180.", next_step="Divide the sum by 3.")
        self.assertEqual(practice.check_question(repeats_given, PASSAGES), [])

    def test_numerical_problems(self):
        self.assertIn("the calculation gives 0.08833, not the stated answer 0.883",
                      practice.check_question(numerical(answer=0.883), PASSAGES))
        self.assertIn("the calculation uses 7.25, which the question does not give",
                      practice.check_question(numerical(expression="(7.25 - 1.2) / 60", answer=0.1008),
                                              PASSAGES))
        self.assertIn("the hint or next step gives the answer away",
                      practice.check_question(numerical(next_step="It comes to 0.0883."), PASSAGES))
        self.assertTrue(any(n.startswith("calculation could not be checked")
                            for n in practice.check_question(numerical(expression="open('x')"), PASSAGES)))
        self.assertIn("no unit for the answer", practice.check_question(numerical(unit=" "), PASSAGES))


class FakeLLM:
    model = "fake-model"

    def __init__(self, replies):
        self.replies, self.prompts, self.systems = list(replies), [], []

    def complete_json(self, system, prompt, schema, max_output_tokens):
        self.systems.append(system)
        self.prompts.append(prompt)
        return {"questions": self.replies.pop(0)}


class GenerateTest(unittest.TestCase):
    def test_generate_then_redo_only_what_the_owner_marked(self):
        llm = FakeLLM([[mcq(), mcq(text="What is f0?", options=["Initial rate", "Final", "k", "t"]),
                        numerical(), numerical(answer=5)],
                       [numerical(text="Find 6.5 - 1.2 in cm/h.", expression="6.5 - 1.2", answer=5.3,
                                  solution="5.3 cm/h", next_step="Subtract.")]])
        made = practice.generate("CE361", TOPIC, PASSAGES, llm)
        self.assertIn("Write 2 quick multiple-choice questions and 2 practice", llm.systems[0])
        self.assertIn("Infiltration ‹rate›", llm.prompts[0])
        self.assertEqual([q["question_id"] for q in made.questions],
                         ["infiltration-g1", "infiltration-g2", "infiltration-g3", "infiltration-g4"])
        self.assertEqual(made.questions[3]["notes"][0][:20], "the calculation give")
        self.assertEqual(made.notes, [])
        made.questions[1]["status"] = practice.APPROVED
        made.questions[3].update(status=practice.REDO, review_note="Fix the answer.")
        again = practice.generate("CE361", TOPIC, PASSAGES, llm, earlier=made)
        self.assertIn("Write 0 quick multiple-choice questions and 1 practice", llm.systems[1])
        self.assertIn("written again: Fix the answer.", llm.prompts[1])
        self.assertIn("Already kept, do not repeat: What is f0?", llm.prompts[1])
        self.assertEqual([q["question_id"] for q in again.questions],
                         ["infiltration-g1", "infiltration-g2", "infiltration-g3", "infiltration-g5"])
        self.assertEqual(again.questions[1]["status"], "approved")
        self.assertEqual((again.questions[3]["status"], again.questions[3]["notes"]), ("unreviewed", []))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "CE361" / "infiltration.json"
            practice.save(again, path)
            self.assertEqual(practice.load(path), again)

    def test_a_topic_without_quick_questions_gets_a_note(self):
        made = practice.generate("CE361", TOPIC, PASSAGES, FakeLLM([[numerical()]]))
        self.assertIn("the diagnostic has nothing for this topic", made.notes[0])


if __name__ == "__main__":
    unittest.main()
