"""Timing, marking and results of a mock paper (our own code, no LLM).

Timing. The paper's clock starts when the student starts it (the database
records that time, so a refresh or a lost connection does not reset it). A
paper in parts runs its sections one after another, each with its own time; a
section ends at its time limit or when the student finishes it early, and the
next one starts then. Answers are accepted until a section's end plus
MOCK_GRACE_SECONDS (for a slow connection). When the last section ends, the
paper is marked with the saved answers.

Marking, as the papers do it:

- TRUE/FALSE: the marks for a right answer; with negative marking, minus the
  marks for a wrong one; nothing for no answer.
- Options: the marks only if exactly the correct options are ticked (with more
  than one correct option, all of them and no other).
- Numerical: each part's marks if its value is within NUMERIC_TOLERANCE.
- Theory: self-marked against the model answer after the paper (got it /
  partly / not yet: all, half or none of the marks), and labelled as such.

Results: the total, each section and each topic (marks got of marks possible).
Each topic's mock score (its marks over its possible marks, at least 0) updates
its mastery once, like a practice answer, so readiness and the plan follow.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from preppath import config
from preppath.mock.blueprint import NUMERICAL, OPTIONS, THEORY, TRUEFALSE
from preppath.practice.calc import close
from preppath.practice.mastery import SELF_MARKS, updated


# ------------------------------------------------------------------ timing

def schedule(started: datetime, minutes: list[int], ended_early: list[datetime]) -> list[tuple[datetime, datetime]]:
    """Each section's (start, end): the time limit, or earlier if it was finished early."""
    times, start = [], started
    for n, limit in enumerate(minutes):
        end = start + timedelta(minutes=limit)
        if n < len(ended_early) and ended_early[n] < end:
            end = max(ended_early[n], start)
        times.append((start, end))
        start = end
    return times


def current_section(times: list[tuple[datetime, datetime]], now: datetime) -> int | None:
    """The section running now, or None when the paper is over."""
    for n, (_, end) in enumerate(times):
        if now < end:
            return n
    return None


def accepts(times: list[tuple[datetime, datetime]], section: int, now: datetime) -> bool:
    """Whether an answer to this section may still be saved."""
    start, end = times[section]
    return start <= now <= end + timedelta(seconds=config.MOCK_GRACE_SECONDS)


# ------------------------------------------------------------------ marking

def mark(question: dict, answer) -> float:
    """Marks for one answer. `answer`: an option index (TRUE/FALSE), a list of option
    indices (options), a list of numbers or None per part (numerical), or a
    self-mark (theory: "got it", "partly", "not yet"). None means not answered."""
    marks = float(question["marks"])
    kind = question["kind"]
    if answer is None or answer == [] or answer == "":
        return 0.0
    if kind == TRUEFALSE:
        if answer in question["correct"]:
            return marks
        return -marks if question.get("negative") else 0.0
    if kind == OPTIONS:
        chosen = sorted(set(answer if isinstance(answer, list) else [answer]))
        return marks if chosen == sorted(set(question["correct"])) else 0.0
    if kind == NUMERICAL:
        got = 0.0
        for part, value in zip(question["parts"], answer):
            if value is not None and close(float(value), float(part["answer"])):
                got += float(part["marks"])
        return got
    if kind == THEORY:
        return marks * SELF_MARKS.get(answer, 0.0)
    raise ValueError(f"cannot mark a question of kind {kind!r}")


@dataclass
class Score:
    got: float = 0.0
    possible: float = 0.0

    def add(self, got: float, possible: float) -> None:
        self.got += got
        self.possible += possible


@dataclass
class Result:
    marks: dict[str, float]  # question ID -> marks
    total: Score
    sections: dict[str, Score]
    topics: dict[str, Score]
    answered: int
    self_marked: int  # theory questions the student marked
    negative: float = 0.0  # marks lost to negative marking
    notes: list[str] = field(default_factory=list)


def mark_paper(questions: list[dict], answers: dict) -> Result:
    marks, total, sections, topics = {}, Score(), {}, {}
    answered = self_marked = 0
    negative = 0.0
    for q in questions:
        answer = answers.get(q["question_id"])
        got = mark(q, answer)
        marks[q["question_id"]] = got
        if answer not in (None, [], "") and not (q["kind"] == NUMERICAL and all(v is None for v in answer)):
            answered += 1
            self_marked += q["kind"] == THEORY
        if got < 0:
            negative -= got
        total.add(got, float(q["marks"]))
        sections.setdefault(q["section"], Score()).add(got, float(q["marks"]))
        topics.setdefault(q["topic_id"], Score()).add(got, float(q["marks"]))
    return Result(marks, total, sections, topics, answered, self_marked, negative)


def topic_scores(result: Result) -> dict[str, float]:
    """Each topic's score from 0 to 1 (negative marks count down to 0, not below)."""
    return {tid: max(0.0, s.got) / s.possible for tid, s in result.topics.items() if s.possible > 0}


def new_mastery(old: dict[str, float], result: Result) -> dict[str, float]:
    """Mastery after the paper: one update per topic it tested."""
    return {tid: updated(old.get(tid, 0.0), score) for tid, score in topic_scores(result).items()}
