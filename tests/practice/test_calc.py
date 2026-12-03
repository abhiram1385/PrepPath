import math
import unittest

from preppath.practice.calc import CalcError, close, evaluate


class EvaluateTest(unittest.TestCase):
    def test_arithmetic_functions_names_and_caret_power(self):
        self.assertAlmostEqual(evaluate("0.278 * 0.6 * 50 * 2.5"), 20.85)
        self.assertAlmostEqual(evaluate("2^3 + -1"), 7)
        self.assertAlmostEqual(evaluate("sqrt(Q / (pi * K))", {"Q": 4 * math.pi, "K": 1}), 2)
        self.assertAlmostEqual(evaluate("log(e) + log10(100) + max(1, 3)"), 6)

    def test_refuses_anything_but_arithmetic(self):
        for bad in ("__import__('os').system('dir')", "().__class__", "open('x')", "[1, 2][0]",
                    "'a' * 3", "lambda: 1", "x", "1 if 1 else 2", "2 << 3", "abs(x=1)"):
            with self.subTest(bad=bad), self.assertRaises(CalcError):
                evaluate(bad)

    def test_limits_and_bad_maths(self):
        for bad in ("10 ** 1000", "9" * 600, "1 / 0", "sqrt(-1)", "1e308 * 10", "1 +"):
            with self.subTest(bad=bad), self.assertRaises(CalcError):
                evaluate(bad)


class CloseTest(unittest.TestCase):
    def test_relative_tolerance(self):
        self.assertTrue(close(34.5, 34.0))  # 1.5% off
        self.assertFalse(close(36.0, 34.0))  # 6% off
        self.assertTrue(close(0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
