"""The course facts passage (preppath/chat/facts.py), with invented topics."""

import unittest

from preppath.chat.facts import FACTS_PATH, course_facts

TOPICS = [
    {"course_code": "XY101", "topic_id": "inf", "name": "Infiltration", "unit": "Losses",
     "pyq_weight": 0.5, "study_order": 2},
    {"course_code": "XY101", "topic_id": "rain", "name": "Rainfall", "unit": "Precipitation",
     "pyq_weight": 0.3, "study_order": 1},
    {"course_code": "XY101", "topic_id": "gw", "name": "Groundwater", "unit": "Subsurface",
     "pyq_weight": 0.2, "study_order": 3},
    {"course_code": "OTHER", "topic_id": "x", "name": "Not this course", "pyq_weight": 1.0, "study_order": 1},
]
QUESTIONS = [
    {"question_id": "midsem-2023-q-1", "source": "pyq", "exam_type": "midsem", "year": 2023,
     "marks": 10, "topic_ids": ["inf"]},
    {"question_id": "midsem-2023-q-2", "source": "pyq", "exam_type": "midsem", "year": 2023,
     "marks": 6, "topic_ids": ["inf", "rain"]},
    {"question_id": "endsem-2024-q-1", "source": "pyq", "exam_type": "endsem", "year": 2024,
     "marks": 8, "topic_ids": ["gw"]},
    {"question_id": "gen-inf-1", "source": "generated", "marks": 99, "topic_ids": ["gw"]},
]


class FactsTest(unittest.TestCase):
    def test_topics_weights_and_past_paper_marks(self):
        facts = course_facts("XY101", TOPICS, QUESTIONS)
        self.assertEqual((facts.path, facts.link, facts.drive_id), (FACTS_PATH, "", ""))
        self.assertEqual(facts.source, "PrepPath course facts (topics and past-paper marks)")
        text = facts.text
        self.assertIn("2 papers: endsem 2024, midsem 2023", text)
        # Study order, with marks of a shared question split between its topics.
        self.assertLess(text.index("1. Rainfall"), text.index("2. Infiltration"))
        self.assertIn("2. Infiltration (Losses; 50.0%; 2 questions; 13.0 marks)", text)
        self.assertIn("1. Rainfall (Precipitation; 30.0%; 1 questions; 3.0 marks)", text)
        self.assertIn("3. Groundwater (Subsurface; 20.0%; 1 questions; 8.0 marks)", text)  # generated not counted
        self.assertIn("Highest PYQ weight: Infiltration 50.0%; Rainfall 30.0%; Groundwater 20.0%.", text)
        self.assertIn("Asked most in midsem papers: Infiltration, Rainfall.", text)
        self.assertIn("Asked most in endsem papers: Groundwater.", text)
        self.assertNotIn("Not this course", text)
        self.assertIn("do not guarantee", text)

    def test_no_topics_means_no_facts(self):
        self.assertIsNone(course_facts("NONE", TOPICS, QUESTIONS))
        self.assertIn("0 papers: none", course_facts("XY101", TOPICS, []).text)


if __name__ == "__main__":
    unittest.main()
