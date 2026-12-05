"""Conversation starters for a new, empty chat on Ask (2026-12-06, owner's request).

Four questions a student might begin with: what matters most for the exam, then an
explanation, the past papers and a worked numerical, each on one of the course's
published topics with the highest past-paper (PYQ) weight. So they change with the
course and need no list kept by hand. Without published topics there are general ones.
"""

from preppath import config

EXAM_FOCUS = "Which topics matter most for the exam?"
GENERAL = (
    EXAM_FOCUS,
    "Explain a key idea of this course simply",
    "What kind of questions come in the exams?",
    "Solve a typical numerical of this course step by step",
)


def starters(course_code: str, topics: list[dict]) -> list[str]:
    """The starters for one course; `topics` may hold every course's published rows."""
    rows = [t for t in topics or [] if t.get("course_code") == course_code and t.get("name")]
    rows.sort(key=lambda t: (-float(t.get("pyq_weight") or 0), t.get("study_order") or 0, t["name"]))
    names = []
    for row in rows:
        name = topic_phrase(row["name"])
        if name and name.lower() not in {n.lower() for n in names}:
            names.append(name)
    if len(names) < 3:
        return list(GENERAL)
    first, second, third = names[:3]
    return [
        EXAM_FOCUS,
        f"Explain {first} simply",
        f"What came in past papers on {second}?",
        f"Solve a numerical on {third} step by step",
    ]


def topic_phrase(name: str) -> str:
    """A topic name to put inside a sentence: the part before a colon, without a capital
    first letter when the rest is in lower case ("Precipitation data analysis" →
    "precipitation data analysis"); names in title case or starting with a name of a
    person ("Unit Hydrograph", "Gumbel's distribution") are kept as they are. Long names
    are cut at a word."""
    phrase = " ".join(name.split(":", 1)[0].split())
    words = phrase.split(" ")
    title_case = any(w[:1].isupper() for w in words[1:] if w[:1].isalpha() and len(w) > 3)
    first = words[0] if words else ""
    if (first and not title_case and first[1:].islower() and not first.lower().endswith("'s")):
        phrase = first[0].lower() + phrase[1:]
    limit = config.CHAT_STARTER_TOPIC_CHARS
    if len(phrase) > limit:
        phrase = phrase[:limit].rsplit(" ", 1)[0].rstrip(",;-")
    return phrase
