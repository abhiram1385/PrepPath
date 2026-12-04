"""Course facts for the doubt chat (our own code): the reviewed topics and the past papers.

Students ask about the course itself: "which topic has the highest chance of being
in the exam?", "what should I focus on for the midsem?". The course material
cannot answer that, but PrepPath's published topics can: their study order, units,
share of past-paper marks and PYQ weight (preppath/topics/weights.py). This module
turns them into one passage the chat can cite as "PrepPath course facts".
"""

from collections import Counter
from dataclasses import dataclass

from preppath.chat.search import Passage

FACTS_PATH = "PrepPath"  # Passage.path of the facts passage; no Drive file behind it
TOP = 5


@dataclass
class FactsPassage(Passage):
    """A passage written by PrepPath from the published topics, not a page of a file."""

    @property
    def link(self) -> str:
        return ""

    @property
    def source(self) -> str:
        return "PrepPath course facts (topics and past-paper marks)"


def course_facts(course_code: str, topics: list[dict], questions: list[dict]) -> FactsPassage | None:
    """One passage with the course's topics and past-paper figures, or None without topics.
    `topics` may hold every course's rows; `questions` are the course's question rows
    (only past-paper ones, source "pyq", are counted)."""
    rows = sorted((t for t in topics if t.get("course_code") == course_code),
                  key=lambda t: (t.get("study_order") or 0, t.get("name", "")))
    if not rows:
        return None
    pyq = [q for q in questions if q.get("source") == "pyq" and q.get("course_code", course_code) == course_code]
    # A paper is the part of the question id before "-q-" (two quizzes of one year are two papers).
    papers = sorted({(q.get("exam_type", ""), str(q.get("year", "")), q.get("question_id", "").split("-q-")[0])
                     for q in pyq})
    names = {t["topic_id"]: t.get("name", t["topic_id"]) for t in rows}
    marks, counts = Counter(), Counter()
    for q in pyq:
        for topic_id in q.get("topic_ids") or []:
            counts[topic_id] += 1
            marks[topic_id] += float(q.get("marks") or 0) / max(1, len(q.get("topic_ids") or []))
    lines = [
        f"Course facts for {course_code}, from PrepPath's reviewed topic list and the past papers in "
        f"the course material ({len(papers)} papers: "
        + (", ".join(f"{exam} {year}".strip() for exam, year, _ in papers) or "none") + ").",
        "PYQ weight is PrepPath's estimate of how likely a topic is to be examined: the share of "
        "past-paper marks, blended toward an equal share when there are few papers. Past papers "
        "show what was asked before; they do not guarantee what will be asked.",
        "",
        "Topics in study order (unit; PYQ weight; past-paper questions; past-paper marks):",
    ]
    for number, t in enumerate(rows, start=1):
        lines.append(f"{number}. {t.get('name', t['topic_id'])} ({t.get('unit', '')}; "
                     f"{100 * float(t.get('pyq_weight') or 0):.1f}%; {counts[t['topic_id']]} questions; "
                     f"{marks[t['topic_id']]:.1f} marks)")
    top = sorted(rows, key=lambda t: -float(t.get("pyq_weight") or 0))[:TOP]
    lines += ["", "Highest PYQ weight: " + "; ".join(
        f"{t.get('name', t['topic_id'])} {100 * float(t.get('pyq_weight') or 0):.1f}%" for t in top) + "."]
    by_exam = Counter()
    for q in pyq:
        for topic_id in q.get("topic_ids") or []:
            by_exam[(q.get("exam_type", ""), topic_id)] += 1
    for exam in sorted({e for e, _, _ in papers if e}):
        asked = [names[t] for (e, t), _ in by_exam.most_common() if e == exam and t in names]
        if asked:
            lines.append(f"Asked most in {exam} papers: {', '.join(asked[:TOP])}.")
    return FactsPassage(chunk_id=f"facts-{course_code}", path=FACTS_PATH, name="PrepPath course facts",
                        page=0, heading="Course facts", text="\n".join(lines), drive_id="")
