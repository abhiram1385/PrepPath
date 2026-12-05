"""Conversation starters for a new chat on Ask (preppath/chat/starters.py)."""

import unittest

from preppath.chat import starters as s

TOPICS = [
    {"course_code": "XY101", "name": "Precipitation data analysis", "pyq_weight": 0.087, "study_order": 2},
    {"course_code": "XY101", "name": "Hydrologic storage routing", "pyq_weight": 0.095, "study_order": 9},
    {"course_code": "XY101", "name": "Unit Hydrograph", "pyq_weight": 0.076, "study_order": 5},
    {"course_code": "XY101", "name": "Evaporation", "pyq_weight": 0.01, "study_order": 1},
    {"course_code": "ZZ999", "name": "Pile foundations", "pyq_weight": 0.5, "study_order": 1},
]


class StartersTest(unittest.TestCase):
    def test_the_three_topics_with_the_highest_past_paper_weight(self):
        self.assertEqual(s.starters("XY101", TOPICS), [
            "Which topics matter most for the exam?",
            "Explain hydrologic storage routing simply",
            "What came in past papers on precipitation data analysis?",
            "Solve a numerical on Unit Hydrograph step by step",
        ])

    def test_without_three_topics_the_general_starters(self):
        self.assertEqual(s.starters("NOPE1", TOPICS), list(s.GENERAL))
        self.assertEqual(s.starters("XY101", TOPICS[:2]), list(s.GENERAL))
        self.assertEqual(s.starters("XY101", []), list(s.GENERAL))
        self.assertEqual(s.starters("XY101", None), list(s.GENERAL))

    def test_a_topic_is_used_once(self):
        rows = [{"course_code": "A1", "name": "Infiltration", "pyq_weight": 0.3},
                {"course_code": "A1", "name": "infiltration", "pyq_weight": 0.2},
                {"course_code": "A1", "name": "Runoff", "pyq_weight": 0.1},
                {"course_code": "A1", "name": "Wells", "pyq_weight": 0.0}]
        self.assertEqual(s.starters("A1", rows)[1:], ["Explain infiltration simply",
                                                      "What came in past papers on runoff?",
                                                      "Solve a numerical on wells step by step"])

    def test_topic_phrases(self):
        for name, phrase in (
            ("Precipitation data analysis", "precipitation data analysis"),
            ("Unit Hydrograph", "Unit Hydrograph"),
            ("Gumbel's and Log-Pearson Type-III distributions", "Gumbel's and Log-Pearson Type-III"),
            ("Earth Pressure Theories: Coulomb and Rankine Approaches", "Earth Pressure Theories"),
            ("SPT and CPT tests", "SPT and CPT tests"),
            ("  Darcy's   law ", "Darcy's law"),
        ):
            self.assertEqual(s.topic_phrase(name), phrase, name)
        self.assertLessEqual(len(s.topic_phrase("Very " * 30)), 45)


if __name__ == "__main__":
    unittest.main()
