import unittest

from preppath.practice import hints
from preppath.topics.graph import Topic
from tests.lessons.test_lesson import PASSAGES

TOPIC = Topic("infiltration", "Infiltration", "U", "How water enters soil")
NUMERICAL = {"question_id": "q1", "text": "f0 = 6.5 cm/h and fc = 1.2 cm/h. Find f at 0.5 h.",
             "solution": "Key: 1.85 cm/h"}
TRUE_FALSE = {"question_id": "q2", "text": "Horton's equation gives the final rate fc. True or false?",
              "solution": "TRUE"}


def hint(qid="q1", **changes):
    item = {"question_id": qid, "hint": "Use Horton's equation.",
            "next_step": "Put f0 = 6.5 and fc = 1.2 into f = fc + (f0 - fc) e^(-kt).", "cites": [1]}
    return {**item, **changes}


class CheckTest(unittest.TestCase):
    def test_good_hint_passes(self):
        self.assertEqual(hints.check_hint(hint(), NUMERICAL, PASSAGES), [])

    def test_invented_numbers_bad_citations_and_give_aways(self):
        self.assertIn("4.5 not found in the question or the cited passages",
                      hints.check_hint(hint(hint="Expect about 4.5 cm/h."), NUMERICAL, PASSAGES))
        self.assertIn("gives away the answer key",
                      hints.check_hint(hint(next_step="It comes to 1.85 cm/h."), NUMERICAL, PASSAGES))
        self.assertIn("gives away the answer key",
                      hints.check_hint(hint("q2", next_step="So the statement is true."), TRUE_FALSE, PASSAGES))
        self.assertIn("cites passages that do not exist (7)",
                      hints.check_hint(hint(cites=[1, 7]), NUMERICAL, PASSAGES))
        self.assertIn("hint is empty", hints.check_hint(hint(hint=" "), NUMERICAL, PASSAGES))


class GenerateTest(unittest.TestCase):
    def test_unknown_and_repeated_ids_dropped_and_missing_ones_noted(self):
        class FakeLLM:
            model = "fake-model"

            def complete_json(self, system, prompt, schema, max_output_tokens):
                self.prompt = prompt
                return {"hints": [hint(), hint(), hint("made-up")]}

        llm = FakeLLM()
        made = hints.generate("CE361", TOPIC, [NUMERICAL, TRUE_FALSE], PASSAGES, llm)
        self.assertIn('<question id="q2">', llm.prompt)
        self.assertNotIn("Key:", llm.prompt)  # the answer key is never sent
        self.assertEqual([h["question_id"] for h in made.hints], ["q1"])
        self.assertEqual(made.hints[0]["status"], "unreviewed")
        self.assertEqual(made.notes, ["no hint for q2"])


if __name__ == "__main__":
    unittest.main()
