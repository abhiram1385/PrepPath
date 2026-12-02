"""A simple score of how well a page was read.

OCR on handwriting often gives text such as "Tne rnfa11 ~ |x" that is not empty
but is useless. These checks catch most of it without any model.
"""

import re
import unicodedata

from preppath import config
from preppath.index.models import EMPTY, GARBLED, LITTLE_TEXT, OCR, PageQuality

# Letters, digits, spaces, ASCII punctuation, Greek letters and common math signs.
NORMAL_CHARACTERS = re.compile(
    r"[A-Za-z0-9\s!-/:-@\[-`{-~"
    r"Α-ω"  # Greek
    r"±×÷√∑∫∂∆∇≈≠≤≥→←↑↓°²³¹⁰⁻µ·…–—‘’“”•′″∞∝∈⇒⇔]"
)
# A word has two or more letters and at least one vowel.
WORD = re.compile(r"(?=.*[aeiouyAEIOUY])[A-Za-z][A-Za-z'-]+")
NUMBER = re.compile(r"[-+]?[0-9]+(?:[.,][0-9]+)*%?")
# Formula pieces such as e^(-kt), m³/s or φ-index: normal characters with a digit
# or an operator in them.
MATH = re.compile(r"(?=.*[0-9=+\-*/^()<>²³])[A-Za-z0-9.,_=+\-*/^()<>%²³Α-ω]+")


def _plausible(token: str) -> bool:
    """Words, numbers, formula pieces and short symbols such as Q, = or k."""
    return bool(
        len(token) <= 2
        or WORD.fullmatch(token)
        or NUMBER.fullmatch(token)
        or MATH.fullmatch(token)
    )


def page_quality(page: int, text: str, from_ocr: bool) -> PageQuality:
    """Score one page's text. Flags say what is wrong, if anything.

    Word's equation editor writes letters as mathematical italics (𝐻, 𝑅𝑛) and
    subscripts as H₁. NFKC turns these into plain H, Rn and H1 first, so clean
    typed slides are not mistaken for failed OCR.
    """
    text = unicodedata.normalize("NFKC", text).strip()
    chars = len(text)
    tokens = [t.strip(".,;:()[]{}\"'!?") for t in text.split()]
    tokens = [t for t in tokens if t]
    good = sum(1 for t in tokens if _plausible(t))
    word_share = good / len(tokens) if tokens else 0.0
    odd = sum(1 for c in text if not NORMAL_CHARACTERS.match(c))
    odd_share = odd / chars if chars else 0.0

    flags = []
    if from_ocr:
        flags.append(OCR)
    if chars == 0:
        flags.append(EMPTY)
    else:
        if chars < config.QUALITY_MIN_CHARS:
            flags.append(LITTLE_TEXT)
        # A few tokens say little, so very short pages are not judged on words.
        judged = len(tokens) >= 5
        if judged and (
            word_share < config.QUALITY_MIN_WORD_SHARE
            or odd_share > config.QUALITY_MAX_ODD_SHARE
        ):
            flags.append(GARBLED)
    return PageQuality(page, chars, round(word_share, 3), round(odd_share, 3), flags)
