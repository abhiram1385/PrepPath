"""Flag files that may hold students' personal data, so the owner can review them.

Only flag codes are returned. The matched names, numbers and addresses are never
stored or printed.

These are simple text patterns, so a file without flags is NOT proven safe:
- Handwriting and anything inside a picture cannot be read. A scanned page is only
  reported as unchecked, and a picture on a page that also has text is missed.
- A student's name is found only after a label such as "Name:" or "Submitted by:".
  A name on its own, in the text or in a file name, is not found.
- A roll number in the text is found only with a label such as "Roll No", or in a
  list on a page that mentions "roll".
"""

import re
import unicodedata

from preppath.ingest.models import (
    FLAG_ARCHIVE,
    FLAG_EMAIL,
    FLAG_GRADED,
    FLAG_ROLL_NUMBER,
    FLAG_STUDENT_NAME,
    FLAG_UNCHECKED_SCAN,
    FLAG_UNREADABLE,
)
from preppath.ingest.text import ExtractedText

# The lookbehind lets a match start only at the beginning of a word, which also
# keeps the search fast on long runs of dots or underscores. "}" covers the short
# form {first,second}@domain.
EMAIL = re.compile(
    r"(?:(?<![\w.%+-])[\w.%+-]+|\})"
    r"@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)

# File and folder names
#
# \b is not used, because "_" counts as a letter to it and submissions are often
# named like 230000_Firstname_Lastname.zip.

# UUIDs, other long hex codes and camera timestamps contain digit runs that are
# not roll numbers, so they are removed before looking.
NOT_ROLL_NUMBERS = re.compile(
    r"(?i)"
    r"[0-9a-f]{8}(?:[-_]?[0-9a-f]{4}){3}[-_]?[0-9a-f]{12}"  # UUID
    r"|(?<![a-z0-9])(?=[0-9]*[a-f])[0-9a-f]{16,}(?![a-z0-9])"  # long hex code
    r"|(?:img|vid|scan|screenshot)[-_ ]*20\d\d[-_]?[01]\d[-_]?[0-3]\d"  # photo date
    r"[-_ ]*(?:at[-_ ]*)?\d{6}(?!\d)"  # and time
)
# Names are treated strictly: any 6-digit number counts. A 5-digit number (older
# roll numbers) must not touch a letter.
ROLL_IN_NAME = re.compile(
    r"(?<!\d)\d{6}(?!\d)|(?<![A-Za-z0-9])\d{5}(?![A-Za-z0-9])"
)
GRADED_IN_NAME = re.compile(
    r"(?i)(?:graded|checked|evaluated)[-_ ]*"
    r"(?:answer|copy|copies|script|sheet|submission)"
    r"|answer[-_ ]*(?:sheet|script|book)"
    r"|(?:mark|marks|grade|grades)[-_ ]*(?:sheet|list)"
)

# Text inside the file
#
# Course files are full of numbers, so a number counts only with some context.

ROLL_AFTER_LABEL = re.compile(
    r"(?i)(?<![a-z])"
    r"(?:roll[\s._-]*(?:(?:no|nos|num|number|numbers)(?![a-z])|#)"
    r"|roll\s*:"
    r"|student[\s._-]*id(?![a-z]))"
    r"(?:\s*of\s+(?:the\s+)?students?)?"
    r"(?:\s*is(?![a-z]))?"
    r"[\s.:=#|()\[\]_-]*"
    # Small tables come out as "Roll No", "Name", then the values, one per line.
    r"(?:[a-z][a-z .']{0,40}\r?\n\s*){0,3}"
    r"\d{5,9}(?!\d)"
)
# In a table the label is a column heading, far from most of the numbers.
ROLL_WORD = re.compile(r"(?i)(?<![a-z])roll(?:[\s._-]*(?:no|nos|number))?(?![a-z])")
ROLL_IN_LIST = re.compile(r"(?<![\d.])(?:[12]\d{5}|1[0-5]\d{3})(?!\d|\.\d)")
MIN_LISTED_ROLLS = 3  # different numbers on one page

# "Name:" starting a line or form field, or "Student Name:". Words such as
# "Station Name:" or "Course Name:" do not match.
NAME_LABEL = (
    r"(?i:(?:^|[^A-Za-z \t]|(?<![A-Za-z])(?:student(?:'?s)?|candidate(?:'?s)?|your))"
    r"[ \t]*name"
    r"(?:[ \t]+of[ \t]+(?:the[ \t]+)?(?:student|candidate)s?)?"
    r"(?:[ \t]*(?:&|and|/)[ \t]*roll[ \t]*(?:no\.?|number))?"
    r"(?:[ \t]*\([^)\n]{0,40}\))?"
    r"[ \t]*(?::|(?<=[ \t])[-–]))"  # a hyphen needs a space: not "Name-based"
)
SUBMITTED_BY = r"(?i:submitted[ \t]+by)"
# The label followed by something written on the same line...
NAME_SAME_LINE = re.compile(
    rf"(?:{NAME_LABEL}|{SUBMITTED_BY}[ \t]*:)[ \t_.]*(?P<value>[A-Za-z]+)",
    re.MULTILINE,
)
# ...or by a line holding only two to four capitalised words (table cells and
# cover pages often come out this way).
NAME_NEXT_LINE = re.compile(
    rf"(?:{NAME_LABEL}|{SUBMITTED_BY}[ \t]*:?)[ \t_.]*\r?\n\s*"
    r"(?P<value>[A-Z][A-Za-z'.]*(?:[ \t]+[A-Z][A-Za-z'.]*){1,3})[ \t]*$",
    re.MULTILINE,
)
# If one of these follows the label, the field was left blank.
NOT_A_NAME = set(
    "all and answer any batch branch class course date department dept email enter "
    "entry group hall in instructions instructor invigilator marks max maximum no "
    "of please program programme question questions reg registration roll score "
    "seat sec section semester sign signature subject the three time total two "
    "write your".split()
)

# Signs that marks were actually given. "[5 marks]" and "Maximum Marks: 40" on a
# question paper or solution key do not match.
GRADED_IN_TEXT = re.compile(
    r"(?im)"
    # Marks obtained: 18
    r"marks?[ \t]*(?:obtained|awarded|scored|secured)[ \t]*"
    r"(?:[:=][ \t]*\d|[ \t]\d+(?:\.\d+)?[ \t]*/[ \t]*\d)"
    # Score: 18/20
    r"|(?<![a-z])(?:score|marks)[ \t]*[:=][ \t]*\d+(?:\.\d+)?[ \t]*/[ \t]*\d"
    # 18 / 20 pts, and the "Graded ... Student" heading of grading websites
    r"|\d[ \t]*/[ \t]*\d+(?:\.\d+)?[ \t]*pts(?![a-z])"
    r"|^[ \t]*graded[ \t]*\r?\n?[ \t]*student[ \t]*$"
    # Graded by: ...
    r"|(?<![a-z])(?:graded|evaluated)[ \t]+by[ \t]*:"
    # Grade: B+
    r"|^[ \t]*(?:(?:final|overall)[ \t]+)?grade[ \t]*:[ \t]*(?-i:[A-F])[+*-]?[ \t]*$"
)


def find_flags(name: str, path: str, extracted: ExtractedText) -> list[str]:
    """Return the sorted flag codes of a file. An empty list means none found."""
    flags = _flags_from_names(f"{path}\n{name}")
    for page in extracted.pages:
        flags |= _flags_from_page(page)

    if extracted.kind == "archive":
        flags.add(FLAG_ARCHIVE)
    elif not extracted.readable:
        flags.add(FLAG_UNREADABLE)
    # A PDF with no text at all may be handwriting stored as drawn lines.
    no_text = extracted.kind == "pdf" and not any(p.strip() for p in extracted.pages)
    if extracted.has_scanned_pages or (extracted.readable and no_text):
        flags.add(FLAG_UNCHECKED_SCAN)
    return sorted(flags)


def _flags_from_names(names: str) -> set[str]:
    flags = set()
    if ROLL_IN_NAME.search(NOT_ROLL_NUMBERS.sub(" ", names)):
        flags.add(FLAG_ROLL_NUMBER)
    if GRADED_IN_NAME.search(names):
        flags.add(FLAG_GRADED)
    if EMAIL.search(names):
        flags.add(FLAG_EMAIL)
    return flags


def _flags_from_page(page: str) -> set[str]:
    # PDFs often use special spaces and joined letters; this makes them ordinary.
    page = unicodedata.normalize("NFKC", page)
    flags = set()
    if ROLL_AFTER_LABEL.search(page) or _has_roll_list(page):
        flags.add(FLAG_ROLL_NUMBER)
    if _has_filled_name(page):
        flags.add(FLAG_STUDENT_NAME)
    if GRADED_IN_TEXT.search(page):
        flags.add(FLAG_GRADED)
    if EMAIL.search(page):
        flags.add(FLAG_EMAIL)
    return flags


def _has_roll_list(page: str) -> bool:
    if not ROLL_WORD.search(page):
        return False
    return len(set(ROLL_IN_LIST.findall(page))) >= MIN_LISTED_ROLLS


def _has_filled_name(page: str) -> bool:
    for pattern in (NAME_SAME_LINE, NAME_NEXT_LINE):
        for match in pattern.finditer(page):
            words = re.findall(r"[a-z]+", match["value"].lower())
            if not NOT_A_NAME.intersection(words):
                return True
    return False
