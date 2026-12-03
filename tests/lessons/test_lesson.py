import tempfile
import unittest
from pathlib import Path

from preppath.lessons import lesson
from preppath.lessons.passages import Passage, rebuild
from preppath.topics.graph import Topic

PASSAGES = [Passage(1, "c1", "d1", "L7.pdf", 3, "2025", "slides", "Horton",
                    "Horton's equation f = fc + (f0 - fc) e^(-kt), with fc the final rate."),
            Passage(2, "c2", "d2", "Tut.pdf", 1, "2024", "tutorial", "Q1",
                    "Given f0 = 6.5 cm/h, fc = 1.2 cm/h, k = 4.182 per hour, find f at 0.5 h. "
                    "Answer: f = 1.85 cm/h.")]


def point(text, cites):
    return {"text": text, "cites": cites}


GOOD = {
    "why_it_matters": [point("Infiltration decides how much rain becomes runoff.", [1])],
    "explanation": [point("The rate falls from f0 to fc over time.", [1])],
    "formulas": [{"formula": "f = fc + (f0 - fc) e^(-k t)", "symbols": "f: rate (cm/h)",
                  "assumptions": "ponded surface", "cites": [1]}],
    "solved_example": {"problem": "f0 = 6.5 cm/h, fc = 1.2 cm/h, k = 4.182 per hour; f at 0.5 h?",
                       "steps": [point("Put the values into Horton's equation.", [1, 2])],
                       "answer": "f = 1.85 cm/h", "cites": [2]},
    "quick_check": [{"question": "What is fc?", "answer": "The final rate.", "cites": [1]}],
    "sources_differ": [],
    "not_covered": "",
}


class CheckTest(unittest.TestCase):
    def test_good_lesson_passes(self):
        self.assertEqual(lesson.check(GOOD, PASSAGES), [])

    def test_missing_and_unknown_citations_and_invented_numbers(self):
        bad = dict(GOOD, explanation=[point("Unsupported claim.", []), point("Wrong source.", [1, 9])],
                   formulas=[{"formula": "f = 3.7 fc", "symbols": "", "assumptions": "", "cites": [1]}],
                   quick_check=[{"question": "f at 2 h with k = 4.182?", "answer": "0.95", "cites": [2]}])
        notes = lesson.check(bad, PASSAGES)
        self.assertIn("explanation point 1: no citation", notes)
        self.assertIn("explanation point 2: cites passages that do not exist (9)", notes)
        self.assertIn("formula 1: 3.7 not found in the cited passages", notes)
        self.assertIn("quick check 1: 0.95 not found in the cited passages", notes)  # 2 is trivial
        claim = dict(GOOD, why_it_matters=[point("Rates reach 25.4 cm/h.", [1])])
        self.assertIn("why_it_matters point 1: 25.4 not found in the cited passages",
                      lesson.check(claim, PASSAGES))

    def test_label_numbers_count_and_rebuilt_passages_check_the_same(self):
        dated = dict(GOOD, sources_differ=[point("The 2025 slides (L7, page 3) say so.", [1])])
        self.assertEqual(lesson.check(dated, PASSAGES), [])
        records = [{k: v for k, v in vars(p).items() if k != "text"} for p in PASSAGES]
        self.assertEqual(rebuild(records, {"c1": PASSAGES[0].text, "c2": PASSAGES[1].text}), PASSAGES)
        gone = lesson.check(GOOD, rebuild(records, {"c1": PASSAGES[0].text}))  # c2 left the index
        self.assertIn("solved example: 0.5, 1.2, 1.85, 4.182, 6.5 not found in the cited passages", gone)

    def test_not_covered_names_only_what_the_passages_mention(self):
        copied = dict(GOOD, not_covered="The slides show Darcy's law as an image. Horton's k is given.")
        self.assertEqual(lesson.check(copied, PASSAGES),
                         ["not_covered names Darcy, which no passage mentions"])  # Horton is in [1]

    def test_empty_sections_need_a_reason(self):
        notes = lesson.check(dict(GOOD, explanation=[], formulas=[]), PASSAGES)
        self.assertIn("explanation is empty", notes)
        self.assertIn("no formulas and no note saying the material has none", notes)
        self.assertNotIn("no formulas and no note saying the material has none",
                         lesson.check(dict(GOOD, formulas=[], not_covered="No formula is given."), PASSAGES))


class GenerateTest(unittest.TestCase):
    def test_generate_save_load_and_not_enough(self):
        class FakeLLM:
            model = "fake-model"

            def complete_json(self, system, prompt, schema, max_output_tokens):
                self.prompt = prompt
                return GOOD

        llm = FakeLLM()
        topic = Topic("infiltration", "Infiltration <rate>", "U", "How water enters soil")
        made = lesson.generate("CE361", topic, ["Rain"], PASSAGES, llm)
        self.assertIn("[2] Tut.pdf, page 1 (tutorial, 2024)", llm.prompt)
        self.assertIn("Infiltration ‹rate›", llm.prompt)  # quoted, not markup
        self.assertIn("Students already studied: Rain", llm.prompt)
        self.assertNotIn("course owner", llm.prompt)
        lesson.generate("CE361", topic, [], PASSAGES, llm, feedback="Add <units>.")
        self.assertIn("asked for this lesson to be written again: Add ‹units›.", llm.prompt)
        self.assertEqual((made.status, made.notes, made.model), ("unreviewed", [], "fake-model"))
        self.assertNotIn("text", made.passages[0])  # the passage text stays in the index
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "CE361" / "infiltration.detailed.json"
            lesson.save(made, path)
            self.assertEqual(lesson.load(path), made)
        empty = lesson.not_enough("CE361", "transpiration", PASSAGES[:1])
        self.assertEqual(empty.content, {})
        self.assertIn("not enough material", empty.notes[0])


if __name__ == "__main__":
    unittest.main()
