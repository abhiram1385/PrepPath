import unittest

from preppath.practice import mastery

GRAPH = {"wells": ["darcy", "aquifers"], "darcy": ["aquifers"], "aquifers": ["cycle"], "cycle": []}


class MasteryTest(unittest.TestCase):
    def test_update_rule(self):
        self.assertEqual(mastery.updated(0.5, 1.0), 0.65)  # 0.7 x 0.5 + 0.3 x 1
        self.assertEqual(mastery.updated(1.0, 0.0), 0.7)
        self.assertEqual(mastery.updated(0.0, 0.5), 0.15)

    def test_marking(self):
        question = {"kind": "mcq", "correct": 2}
        self.assertEqual((mastery.mark(question, 2), mastery.mark(question, 1)), (1.0, 0.0))
        numerical = {"kind": "numerical", "answer": 34.0}
        self.assertEqual(mastery.mark(numerical, 34.5), 1.0)  # within 2%
        self.assertEqual(mastery.mark(numerical, 3.4), 0.0)
        self.assertEqual(mastery.mark(numerical, None), 0.0)
        self.assertEqual(mastery.SELF_MARKS["partly"], 0.5)

    def test_diagnostic_and_readiness(self):
        start = mastery.diagnostic({"cycle": 1.0, "darcy": 0.0, "wells": None})
        self.assertEqual(start, {"cycle": 1.0, "darcy": 0.0, "wells": 0.0})
        self.assertAlmostEqual(mastery.readiness({"cycle": 1.0, "darcy": 0.5}, {"cycle": 0.6, "darcy": 0.4}), 0.8)
        self.assertEqual(mastery.readiness({}, {"cycle": 1.0}), 0.0)
        self.assertEqual(mastery.readiness({}, {}), 0.0)


class TraceTest(unittest.TestCase):
    def test_walks_up_through_failed_prerequisites(self):
        self.assertEqual(mastery.trace("wells", GRAPH, {}), ("darcy", None))
        self.assertEqual(mastery.trace("wells", GRAPH, {"darcy": False}), ("aquifers", None))
        # darcy failed, aquifers failed: test aquifers' own prerequisite next
        self.assertEqual(mastery.trace("wells", GRAPH, {"darcy": False, "aquifers": False}), ("cycle", None))
        self.assertEqual(mastery.trace("wells", GRAPH, {"darcy": False, "aquifers": False, "cycle": True}),
                         (None, "aquifers"))

    def test_ends_at_the_failed_topic_when_its_prerequisites_pass(self):
        self.assertEqual(mastery.trace("wells", GRAPH, {"darcy": True, "aquifers": True}), (None, "wells"))
        self.assertEqual(mastery.trace("cycle", GRAPH, {}), (None, "cycle"))


if __name__ == "__main__":
    unittest.main()
