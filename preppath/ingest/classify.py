"""Rule-based labels for course files: document type, exam and academic year.

The rules look at the file name first, then the folders (nearest first), then
the first pages. They are starting rules and have not been tuned on real files.
Document text is only searched for words and dates. Nothing written inside a
document is ever treated as an instruction.
"""

import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from preppath import config
from preppath.ingest.models import (
    DOC_TYPES,
    DOWNLOADED,
    EXAM_TYPES,
    Analysis,
    Document,
    Label,
)
from preppath.ingest.store import Store
from preppath.ingest.text import load_text

EXTENSIONS = re.compile(
    r"(?:\.(?:pdf|docx?|pptx?|xlsx?|txt|md|jpe?g|png|tiff?|zip|rar|7z))+\s*$", re.I
)
# Random identifiers are removed first, so their digits are never read as years.
UUID = re.compile(r"[0-9a-f]{8}[-_ ]?(?:[0-9a-f]{4}[-_ ]?){3}[0-9a-f]{12}", re.I)
HEX_ID = re.compile(
    r"(?<![0-9a-z])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{8,}(?![0-9a-z])", re.I
)

# Different spellings are turned into one word before the cues are searched.
# "Pre MidSem" and "Post MidSem" name a part of the semester, not an exam paper.
# For lecture material they tell which exam it is for (decision of 2026-12-02).
SPELLINGS = (
    (r"(?:pre|before|till|until|upto) mid ?(?:sem(?:ester)?s?|terms?)", "premidsem"),
    (r"(?:post|after) mid ?(?:sem(?:ester)?s?|terms?)", "postmidsem"),
    (r"mid (?:and )?end ?(?:sem(?:ester)?s?|terms?)", "midsem endsem"),
    (r"mid ?(?:sem(?:ester)?s?|terms?)", "midsem"),
    (r"end ?(?:sem(?:ester)?s?|terms?)", "endsem"),
    (r"final exam(?:ination)?s?", "endsem"),
    (r"(?:without|no) (?:solutions?|solns?|answers?)", "unsolved"),
)

# Each cue must match whole words, so "lab" does not match "available".
CUES = {
    "midsem": r"midsem",
    "endsem": r"endsem",
    "premidsem": r"premidsem",
    "postmidsem": r"postmidsem",
    "quiz": r"quiz(?:zes)?",
    "exam": r"exams?|examinations?|pyqs?|question papers?|qp|previous years?",
    "solution": r"solutions?|solns?|sols?|solved|answer ?keys?|answers",
    "handout": r"fch|course (?:handout|outline|plan|information)|syllabus",
    "handouts": r"handouts?",
    "lab": r"labs?|laboratory",
    "assignment": r"assignments?|assign|assgn|asgn|homeworks?|hw",
    "tutorial": r"tutorials?|tuts?|problem (?:sets?|sheets?)"
    r"|practice (?:problems?|questions?|sets?|sheets?)",
    "notes": r"notes?|lectures?|lecs?|lect",
    "slides": r"slides?|ppts?",
    "project": r"projects?",
    "book": r"books?|textbooks?|handbook|edition|isbn|[0-9]+ ?(?:st|nd|rd|th) ed(?:n)?",
    "misc": r"print ?outs?|extra|misc|miscellaneous",
}
EXAMS = ("midsem", "endsem", "quiz")
# Lecture material is labelled with the exam whose portion it covers.
LECTURE_TYPES = ("lecture_notes", "slides")
PORTIONS = {"premidsem": "midsem", "postmidsem": "endsem", "midsem": "midsem",
            "endsem": "endsem"}
COURSEWORK = ("lab", "assignment", "tutorial", "project")
# When one name holds several cues, the earlier entry wins:
# "Midsem notes" are notes, and "Assignment 2" is not an exam.
PURPOSES = (
    ("lab", "lab"),
    ("assignment", "assignment"),
    ("tutorial", "tutorial"),
    ("notes", "lecture_notes"),
    ("slides", "slides"),
    ("project", "other"),
    ("midsem", "pyq"),
    ("endsem", "pyq"),
    ("quiz", "pyq"),
    ("exam", "pyq"),
    ("handouts", "handout"),
)

MONTHS = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
MONTH_STARTS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def classify(
    drive_id: str, name: str, path: str, text: str, page_count: int | None = None
) -> Label:
    """Label one file from its names and the text of its first pages."""
    # Nearest source first: the file name, then its folder, then that one's parent.
    sources = [("file name", _cues(name))]
    for folder in reversed(_folders(name, path)):
        sources.append((f"folder '{folder.strip()}'", _cues(folder)))
    extension = Path(name.strip()).suffix.lower()

    doc_type, exam_type, confidence, reasons = _decide(
        sources, extension, text, page_count
    )
    if doc_type in LECTURE_TYPES:
        exam_type, exam_reason = _lecture_exam(sources)
        reasons.append(exam_reason)
    year, year_reason = _find_year(name, _folders(name, path), text, doc_type)
    if year_reason:
        reasons.append(year_reason)
    return Label(
        drive_id,
        doc_type,
        exam_type,
        year=year,
        confidence=confidence,
        source="rules",
        reason="; ".join(reasons),
    )


def classify_course(
    store: Store,
    course_code: str,
    data_dir: Path = config.DATA_DIR,
    cache_dir: Path = config.TEXT_CACHE_DIR,
    fallback: Callable[[Document, str], Label] | None = None,
) -> list[Label]:
    """Label every downloaded file of a course and save the labels.

    The LLM fallback is not implemented and stays off (None) until the owners of
    the material give permission. Only the guard around it exists.
    """
    analyses = store.analyses(course_code)
    labels = []
    for document in store.documents(course_code, DOWNLOADED):
        local = Path(data_dir) / document.local_path if document.local_path else None
        text, page_count, missing = "", None, True
        # Checking first matters: a missing file must not be cached as unreadable.
        if local and document.sha256 and local.is_file():
            extracted = load_text(local, document.sha256, Path(cache_dir))
            text = extracted.first_pages(config.CLASSIFY_PAGES)
            page_count, missing = extracted.page_count, False
        label = classify(
            document.drive_id, document.name, document.path, text, page_count
        )
        if missing:
            label.reason += "; local copy not found, so only names were used"
        if fallback is not None and _may_use_fallback(
            document, label, analyses.get(document.drive_id), text, page_count
        ):
            label = _try_fallback(fallback, document, text, label)
        store.save_label(course_code, label)
        labels.append(label)
    return labels


# The LLM guard


def _may_use_fallback(
    document: Document,
    label: Label,
    analysis: Analysis | None,
    text: str,
    page_count: int | None,
) -> bool:
    """True only if every condition is known to be safe. Unknown means no."""
    if label.confidence >= config.CLASSIFY_MIN_CONFIDENCE:
        return False
    # The privacy checks must exist and must be about this exact file content.
    if analysis is None or not document.sha256 or analysis.sha256 != document.sha256:
        return False
    if not analysis.readable or analysis.flags or analysis.duplicate_of:
        return False
    if label.doc_type == "book" or _looks_like_book(document, text):
        return False
    counts = [n for n in (analysis.page_count, page_count) if n is not None]
    return bool(counts) and max(counts) <= config.FALLBACK_MAX_PAGES


def _looks_like_book(document: Document, text: str) -> bool:
    names = [document.name, *_folders(document.name, document.path)]
    if any("book" in _cues(name) for name in names):
        return True
    return bool(re.search(r"\bisbn\b|all rights reserved", text, re.I))


def _try_fallback(
    fallback: Callable[[Document, str], Label],
    document: Document,
    text: str,
    rules_label: Label,
) -> Label:
    try:
        answer = fallback(document, text)
        valid = (
            answer.drive_id == document.drive_id
            and answer.doc_type in DOC_TYPES
            and answer.exam_type in EXAM_TYPES
            and re.fullmatch(r"(?:20[0-9]{2})?", answer.year) is not None
            and 0 <= answer.confidence <= 1
        )
    except Exception:  # whatever goes wrong, the rules label is still usable
        valid = False
    if not valid:
        reason = rules_label.reason + "; fallback failed, rules label kept"
        return replace(rules_label, reason=reason)
    return replace(answer, source="llm")


# Reading names


def _folders(name: str, path: str) -> list[str]:
    """Folder names from the root down. Drive file names may contain "/"."""
    if name and path.endswith(name):
        parts = path[: -len(name)].split("/")
    else:
        parts = path.split("/")[:-1]
    return [part for part in parts if part.strip()]


def _remove_ids(name: str) -> str:
    name = EXTENSIONS.sub("", name)
    return HEX_ID.sub(" ", UUID.sub(" ", name))


def _words(name: str) -> str:
    """A name as lower-case words: "MidSem_quiz01.pdf" -> "midsem quiz 01"."""
    name = _remove_ids(name)
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)  # MidSem -> Mid Sem
    words = " ".join(re.findall(r"[a-z]+|[0-9]+", name.lower()))
    for pattern, spelling in SPELLINGS:
        words = re.sub(rf"\b(?:{pattern})\b", spelling, words)
    return words


def _cues(name: str) -> set[str]:
    words = _words(name)
    return {cue for cue, pattern in CUES.items() if _has(pattern, words)}


def _has(pattern: str, words: str) -> bool:
    return re.search(rf"\b(?:{pattern})\b", words) is not None


# Choosing the type


def _decide(
    sources: list[tuple[str, set[str]]],
    extension: str,
    text: str,
    page_count: int | None,
) -> tuple[str, str, float, list[str]]:
    """Return (doc_type, exam_type, confidence, reasons)."""
    name_cues = sources[0][1]
    heading = text.strip()[: config.HEADING_CHARS]

    if "handout" in name_cues:
        return "handout", "none", 0.9, ["file name says course handout or syllabus"]

    # A book folder or title, unless the file name says it is course work.
    # Titles often contain words such as "notes" or "lab", so those do not count.
    if not name_cues & {"assignment", *EXAMS}:
        folder = next((s for s in sources[1:] if s[1] - {"solution"}), None)
        if "book" in name_cues:
            return "book", "none", 0.85, ["file name looks like a book"]
        if folder and "book" in folder[1]:
            return "book", "none", 0.85, [f"{folder[0]} holds books"]

    solved = next((i for i, s in enumerate(sources) if "solution" in s[1]), None)
    if solved is not None:
        reasons = [f"{sources[solved][0]} says solutions"]
        confidence = 0.9 if solved == 0 else 0.8
        return _with_exam("solution", sources, heading, confidence, reasons)

    for index, (where, cues) in enumerate(sources):
        found = next(((c, t) for c, t in PURPOSES if c in cues), None)
        if found is None:
            continue
        cue, doc_type = found
        confidence = 0.9 if index == 0 else 0.8 if index == 1 else 0.7
        if cue == "handouts":
            # "Handouts" may mean lecture material rather than the course handout.
            if any("notes" in other for _, other in sources):
                doc_type = "lecture_notes"
            confidence = 0.65
        reasons = [f"{where} says {cue}"]
        if doc_type == "lecture_notes" and extension in (".ppt", ".pptx"):
            doc_type = "slides"
            reasons.append("it is a PowerPoint file")
        if doc_type == "pyq":
            if _heading_says_solution(text):
                reasons.append("first page heading says solutions")
                return _with_exam("solution", sources, heading, 0.7, reasons)
            return _with_exam("pyq", sources, heading, confidence, reasons)
        return doc_type, "none", confidence, reasons

    return _decide_from_content(sources, extension, text, page_count)


def _with_exam(
    doc_type: str,
    sources: list[tuple[str, set[str]]],
    heading: str,
    confidence: float,
    reasons: list[str],
) -> tuple[str, str, float, list[str]]:
    """Add the exam to a question paper or solution: the nearest clue wins."""
    exam = None
    for where, cues in sources:
        exams = [e for e in EXAMS if e in cues]
        if exams:
            exam = exams[0] if len(exams) == 1 else "unknown"
            reasons.append(f"{where} names {' and '.join(exams)}")
            break
        if doc_type == "solution" and cues & set(COURSEWORK):
            reasons.append(f"{where} shows coursework, not an exam")
            return doc_type, "none", confidence, reasons
    if exam is None:
        exams = [e for e in EXAMS if _has(CUES[e], _words(heading))]
        if len(exams) == 1:
            exam, confidence = exams[0], min(confidence, 0.7)
            reasons.append(f"first page names {exam}")
    if exam in (None, "unknown"):
        reasons.append("exam not clear")
        return doc_type, "unknown", min(confidence, 0.5), reasons
    return doc_type, exam, confidence, reasons


def _lecture_exam(sources: list[tuple[str, set[str]]]) -> tuple[str, str]:
    """Which exam's portion lecture material covers: the nearest clue wins.

    "Pre midsem" or "Midsem notes" -> midsem; "Post midsem" -> endsem.
    Without a clue the answer is unknown: the split point differs per course.
    """
    for where, cues in sources:
        exams = {PORTIONS[cue] for cue in PORTIONS if cue in cues}
        if len(exams) == 1:
            exam = exams.pop()
            return exam, f"{where} places it in the {exam} portion"
        if exams:
            return "unknown", f"{where} names both portions"
    return "unknown", "no name says which exam it is for"


def _decide_from_content(
    sources: list[tuple[str, set[str]]],
    extension: str,
    text: str,
    page_count: int | None,
) -> tuple[str, str, float, list[str]]:
    """Used when no name or folder says what the file is."""
    heading = _words(text.strip()[: config.HEADING_CHARS])

    def found(doc_type: str, clue: str):
        return doc_type, "none", 0.65, [f"first page mentions {clue}"]

    # Handouts come first: they also mention quizzes and marks.
    if _has(r"fch|course handout|grading policy|course objectives", heading):
        return found("handout", "a course handout or grading policy")
    exam_words = any(_has(CUES[e], heading) for e in EXAMS)
    if exam_words and _has(r"marks|duration", heading):
        doc_type = "solution" if _heading_says_solution(text) else "pyq"
        reasons = ["first page looks like an exam paper"]
        return _with_exam(doc_type, sources, heading, 0.65, reasons)
    if _has(r"assignment [0-9]+|homework [0-9]+", heading):
        return found("assignment", "an assignment number")
    if _has(r"tutorial(?: sheet)? [0-9]+", heading):
        return found("tutorial", "a tutorial number")
    if _has(r"experiment (?:no )?[0-9]+|lab report", heading):
        return found("lab", "an experiment or lab report")
    if _has(r"lecture [0-9]+", heading):
        doc_type = "slides" if extension in (".ppt", ".pptx") else "lecture_notes"
        return found(doc_type, "a lecture number")
    if _has(r"syllabus", heading):
        return found("handout", "a syllabus")
    if re.search(r"\bisbn\b|all rights reserved", text, re.I):
        return found("book", "an ISBN or rights notice")
    if extension in (".ppt", ".pptx"):
        return "slides", "none", 0.65, ["it is a PowerPoint file"]
    if page_count is not None and page_count >= config.BOOK_PAGES:
        return "book", "none", 0.5, [f"long file ({page_count} pages), no other clue"]
    misc = next((where for where, cues in sources if "misc" in cues), None)
    if misc:
        return "other", "none", 0.4, [f"{misc} holds mixed material"]
    return "unknown", "unknown", 0.0, ["no rule matched"]


def _heading_says_solution(text: str) -> bool:
    """A short heading such as "End Sem Solutions", not an instruction to students."""
    for line in text.strip().splitlines()[:8]:
        words = _words(line)
        if (
            len(words.split()) <= 8
            and _has(r"solutions?|solns?|answer ?keys?|model answers", words)
            and not _has(r"write|your|show|submit", words)
        ):
            return True
    return False


# Choosing the academic year


def _find_year(
    name: str, folders: list[str], text: str, doc_type: str
) -> tuple[str, str]:
    """The first calendar year of the academic year, with the reason, or ""."""
    if doc_type == "book":
        return "", ""  # a publication year is not an academic year
    names = [("file name", name)]
    names += [(f"folder '{f.strip()}'", f) for f in reversed(folders)]
    names = [(where, _remove_ids(value)) for where, value in names]

    # 1. Clear forms: "2025-26", "Spring 2026", or a date.
    for where, value in names:
        year = _stated_year(value, use_dates=True)
        if year:
            return year, f"year from {where}"
    # Only the heading is searched, and dates only where one is normally the
    # date of the paper: hydrology text is full of years of rainfall records.
    dated = doc_type in ("pyq", "solution", "handout", "assignment")
    year = _stated_year(text.strip()[: config.HEADING_CHARS], use_dates=dated)
    if year:
        return year, "year from first page"
    # 2. A year on its own, trusted only in names.
    for where, value in names:
        match = re.search(r"(?<![0-9])(20[0-3][0-9])(?![0-9])", value)
        if match:
            return match[1], f"year from {where} (semester not stated, please check)"
    return "", ""


def _stated_year(value: str, use_dates: bool) -> str:
    value = value.lower().replace("_", " ")

    # Academic year: the second number must be the first plus one.
    pattern = r"(?<![0-9])(20[0-9]{2}) ?[-/–— ] ?((?:20)?[0-9]{2})(?![0-9]|[-/.][0-9])"
    for match in re.finditer(pattern, value):
        if int(match[2]) % 100 == (int(match[1]) + 1) % 100:
            return match[1]

    # Semester: July to December starts the academic year, January onwards ends it.
    join = r" ?(?:to|-|–|&)? ?"
    gap = r" ?[,(-]? ?(20[0-9]{2})(?![0-9])"
    semesters = (
        (rf"\b(?:july?|aug(?:ust)?){join}(?:nov(?:ember)?|dec(?:ember)?){gap}", 0),
        (rf"\b(?:autumn|monsoon|odd)(?: sem(?:ester)?)?{gap}", 0),
        (rf"\bjan(?:uary)?{join}(?:apr(?:il)?|may){gap}", 1),
        (rf"\b(?:spring|even|summer)(?: (?:sem(?:ester)?|term))?{gap}", 1),
    )
    for pattern, years_back in semesters:
        match = re.search(pattern, value)
        if match:
            return str(int(match[1]) - years_back)

    if not use_dates:
        return ""
    # Each pattern gives (month, year): 19/09/2025, 2025-09-19, 19 September 2025.
    dates = []
    day_first = r"(?<![0-9])[0-9]{1,2}[./-]([0-9]{1,2})[./-](20[0-9]{2})(?![0-9])"
    dates += [(int(m[1]), int(m[2])) for m in re.finditer(day_first, value)]
    iso = r"(?<![0-9])(20[0-9]{2})-([0-9]{2})-[0-9]{2}(?![0-9])"
    dates += [(int(m[2]), int(m[1])) for m in re.finditer(iso, value)]
    day = r"(?:[0-9]{1,2}(?:st|nd|rd|th)?,? )?"
    named = rf"\b{MONTHS}\b\.?,? ?{day}(20[0-9]{{2}})(?![0-9])"
    for m in re.finditer(named, value):
        dates.append((MONTH_STARTS.index(m[1][:3]) + 1, int(m[2])))
    for month, year in dates:
        if 1 <= month <= 12:
            return str(year if month >= 7 else year - 1)
    return ""
