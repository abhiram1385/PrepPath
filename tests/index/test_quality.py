import unittest

from preppath.index.quality import page_quality

GOOD = (
    "Infiltration is the flow of water from the ground surface into the soil. "
    "Horton's equation gives the rate f = fc + (f0 - fc) e^(-kt), where k is a "
    "decay constant measured in 1/h."
)


class PageQualityTest(unittest.TestCase):
    def test_normal_text_has_no_flags(self):
        result = page_quality(3, GOOD, from_ocr=False)
        self.assertEqual(result.flags, [])
        self.assertFalse(result.poor)
        self.assertEqual(result.page, 3)
        self.assertGreater(result.word_share, 0.9)

    def test_numbers_greek_and_math_are_normal(self):
        text = "Q = 1.733 m³/s, Δt = 3600 s, φ-index = 0.1185 cm/h, ∑ P ≈ 950 mm " * 3
        self.assertEqual(page_quality(1, text, False).flags, [])

    def test_equation_editor_letters_are_normal(self):
        # Invented slide text in the style of Word's equation editor.
        text = (
            "STORAGE IN A SMALL LAKE 𝑉: volume of water held "
            "𝑄𝑖: inflow 𝑄𝑜: outflow ∆𝑉=𝑄𝑖-𝑄𝑜 -𝐸 with H₁ and 𝛼 = 0.5 per day"
        )
        self.assertEqual(page_quality(1, text, False).flags, [])

    def test_empty_page_is_poor(self):
        result = page_quality(1, "  \n ", from_ocr=True)
        self.assertEqual(result.flags, ["ocr", "empty"])
        self.assertTrue(result.poor)

    def test_garbled_ocr_is_poor(self):
        text = "Tn rnf 11 |x ~~ ;;' qwz trrk ¤¤ xzq b1 pp ∂∂∂ ⌐⌐ ▓▓ zzk " * 4
        result = page_quality(1, text, from_ocr=True)
        self.assertIn("garbled", result.flags)
        self.assertTrue(result.poor)

    def test_short_page_is_noted_but_not_poor(self):
        result = page_quality(1, "Unit Hydrograph", from_ocr=False)
        self.assertEqual(result.flags, ["little_text"])
        self.assertFalse(result.poor)


if __name__ == "__main__":
    unittest.main()
