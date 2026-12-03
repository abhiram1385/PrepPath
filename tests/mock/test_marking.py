"""Timing, marking and results of a mock paper."""

import unittest
from datetime import datetime, timedelta, timezone

from preppath.mock import marking
from preppath.mock.blueprint import NUMERICAL, OPTIONS, THEORY, TRUEFALSE

START = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


def q(qid, kind, marks, topic="rain", section="Part I", **more):
    return {"question_id": qid, "kind": kind, "marks": marks, "topic_id": topic, "section": section, **more}


QUESTIONS = [
    q("tf1", TRUEFALSE, 0.5, options=["TRUE", "FALSE"], correct=[0], negative=True),
    q("tf2", TRUEFALSE, 0.5, topic="floods", options=["TRUE", "FALSE"], correct=[1], negative=True),
    q("op1", OPTIONS, 1, options=["a", "b", "c", "d"], correct=[0, 2], multiple=True),
    q("op2", OPTIONS, 3, topic="floods", options=["a", "b", "c", "d"], correct=[1]),
    q("nu1", NUMERICAL, 5, section="Part II", parts=[{"answer": 5.3, "marks": 2.5}, {"answer": 0.0883, "marks": 2.5}]),
    q("th1", THEORY, 2, topic="floods", section="Part II"),
]


class TimingTest(unittest.TestCase):
    def test_parts_run_one_after_another(self):
        times = marking.schedule(START, [60, 120], [])
        self.assertEqual(times, [(START, START + timedelta(minutes=60)),
                                 (START + timedelta(minutes=60), START + timedelta(minutes=180))])
        self.assertEqual(marking.current_section(times, START + timedelta(minutes=59)), 0)
        self.assertEqual(marking.current_section(times, START + timedelta(minutes=60)), 1)
        self.assertIsNone(marking.current_section(times, START + timedelta(minutes=180)))

    def test_finishing_early_starts_the_next_part(self):
        early = START + timedelta(minutes=20)
        times = marking.schedule(START, [60, 120], [early])
        self.assertEqual(times[0], (START, early))
        self.assertEqual(times[1], (early, early + timedelta(minutes=120)))
        handed_in = early + timedelta(minutes=5)
        times = marking.schedule(START, [60, 120], [early, handed_in])
        self.assertIsNone(marking.current_section(times, handed_in))
        # a time before the part's start (a clock mix-up) never makes it run backwards
        self.assertEqual(marking.schedule(START, [60], [START - timedelta(minutes=5)])[0], (START, START))

    def test_answers_accepted_until_the_grace_ends(self):
        times = marking.schedule(START, [60], [])
        end = START + timedelta(minutes=60)
        self.assertTrue(marking.accepts(times, 0, end + timedelta(seconds=59)))
        self.assertFalse(marking.accepts(times, 0, end + timedelta(seconds=61)))
        self.assertFalse(marking.accepts(times, 0, START - timedelta(seconds=1)))


class MarkTest(unittest.TestCase):
    def test_true_false_with_negative_marking(self):
        tf = QUESTIONS[0]
        self.assertEqual(marking.mark(tf, 0), 0.5)
        self.assertEqual(marking.mark(tf, 1), -0.5)
        self.assertEqual(marking.mark(tf, None), 0)
        self.assertEqual(marking.mark({**tf, "negative": False}, 1), 0)

    def test_options_need_exactly_the_correct_ones(self):
        multiple, single = QUESTIONS[2], QUESTIONS[3]
        self.assertEqual(marking.mark(multiple, [2, 0]), 1)
        self.assertEqual(marking.mark(multiple, [0]), 0)
        self.assertEqual(marking.mark(multiple, [0, 1, 2]), 0)
        self.assertEqual(marking.mark(single, [1]), 3)
        self.assertEqual(marking.mark(single, 1), 3)
        self.assertEqual(marking.mark(single, []), 0)

    def test_numerical_parts_and_theory(self):
        numerical, written = QUESTIONS[4], QUESTIONS[5]
        self.assertEqual(marking.mark(numerical, [5.35, 0.0883]), 5)  # 5.35 is within 2% of 5.3
        self.assertEqual(marking.mark(numerical, [5.3, None]), 2.5)
        self.assertEqual(marking.mark(numerical, [6, 1]), 0)
        self.assertEqual(marking.mark(written, "got it"), 2)
        self.assertEqual(marking.mark(written, "partly"), 1)
        self.assertEqual(marking.mark(written, "not yet"), 0)
        with self.assertRaises(ValueError):
            marking.mark(q("x", "essay", 1), "text")


class PaperTest(unittest.TestCase):
    def test_totals_sections_topics_and_mastery(self):
        answers = {"tf1": 0, "tf2": 0, "op1": [0, 2], "nu1": [5.3, None], "th1": "partly"}
        result = marking.mark_paper(QUESTIONS, answers)
        self.assertEqual(result.marks, {"tf1": 0.5, "tf2": -0.5, "op1": 1, "op2": 0, "nu1": 2.5, "th1": 1})
        self.assertEqual((result.total.got, result.total.possible), (4.5, 12))
        self.assertEqual((result.sections["Part I"].got, result.sections["Part I"].possible), (1, 5))
        self.assertEqual((result.sections["Part II"].got, result.sections["Part II"].possible), (3.5, 7))
        self.assertEqual((result.answered, result.self_marked, result.negative), (5, 1, 0.5))
        scores = marking.topic_scores(result)
        self.assertEqual(scores, {"rain": 4 / 6.5, "floods": 0.5 / 5.5})
        mastery = marking.new_mastery({"rain": 0.5}, result)
        self.assertAlmostEqual(mastery["rain"], round(0.7 * 0.5 + 0.3 * 4 / 6.5, 4))
        self.assertAlmostEqual(mastery["floods"], round(0.3 * 0.5 / 5.5, 4))

    def test_a_topic_never_scores_below_zero(self):
        result = marking.mark_paper(QUESTIONS[:2], {"tf1": 1, "tf2": 0})
        self.assertEqual(marking.topic_scores(result), {"rain": 0.0, "floods": 0.0})
        self.assertEqual(result.total.got, -1)

    def test_an_empty_numerical_answer_is_not_counted_as_answered(self):
        result = marking.mark_paper(QUESTIONS, {"nu1": [None, None]})
        self.assertEqual(result.answered, 0)


if __name__ == "__main__":
    unittest.main()
