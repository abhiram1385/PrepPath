"""Mastery, marking, the prerequisite trace and readiness (our own code, no LLM).

- Mastery is a number from 0 to 1 per topic. The diagnostic sets it: 1 for a
  right answer, 0 for a wrong one or "not studied yet".
- After each practice answer: new mastery = 0.7 x old + 0.3 x score (the
  weights are in config), where the score is 1 or 0 for a marked answer and
  1, 0.5 or 0 for a self-marked past-paper answer (got it / partly / not).
- Prerequisite trace: when a student fails a topic, its prerequisites are
  tested one quick question at a time, walking up the graph through every
  failed one, until a topic whose own prerequisites are all passed: the
  earliest weak topic, which the plan then puts first.
- Readiness: the mean mastery over the course's topics, weighted by PYQ weight.
"""

from preppath import config
from preppath.practice.calc import close
from preppath.practice.questions import MCQ, NUMERICAL

SELF_MARKS = {"got it": 1.0, "partly": 0.5, "not yet": 0.0}


def updated(old: float, score: float) -> float:
    weight = config.MASTERY_OLD_WEIGHT
    return round(min(1.0, max(0.0, weight * old + (1 - weight) * score)), 4)


def mark(question: dict, answer) -> float:
    """Score 1 or 0 for a generated question: the chosen option index, or a number."""
    if question["kind"] == MCQ:
        return float(answer == question["correct"])
    if question["kind"] == NUMERICAL:
        return float(answer is not None and close(float(answer), float(question["answer"])))
    raise ValueError(f"cannot mark a question of kind {question['kind']!r}")


def diagnostic(results: dict[str, float | None]) -> dict[str, float]:
    """Starting mastery from the diagnostic: topic ID -> score (None = not studied yet)."""
    return {topic: float(score or 0.0) for topic, score in results.items()}


def failed(score: float) -> bool:
    return score < config.PASS_SCORE


def trace(topic_id: str, prerequisites: dict[str, list[str]],
          results: dict[str, bool]) -> tuple[str | None, str | None]:
    """The prerequisite trace after `topic_id` was failed.

    `prerequisites`: topic ID -> its prerequisite IDs (from the reviewed graph);
    `results`: the trace's quick checks so far, topic ID -> passed.
    Returns (the next topic to test, None) while the trace goes on, and
    (None, the earliest weak topic) when it ends.
    """
    current, seen = topic_id, {topic_id}
    while True:
        parents = prerequisites.get(current, [])
        untested = [p for p in parents if p not in results]
        if untested:
            return untested[0], None
        weak = [p for p in parents if not results[p] and p not in seen]
        if not weak:
            return None, current
        current = weak[0]
        seen.add(current)


def readiness(mastery: dict[str, float], weights: dict[str, float]) -> float:
    """Mean mastery weighted by PYQ weight, from 0 to 1. Topics without mastery count as 0."""
    total = sum(weights.values())
    if total <= 0:
        return 0.0
    return sum(w * mastery.get(topic, 0.0) for topic, w in weights.items()) / total
