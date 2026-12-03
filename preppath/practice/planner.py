"""The study planner (our own code, no LLM).

Given a course's reviewed topics, a student's mastery, the exam date and the
hours they can study each day, it makes a day-by-day plan up to the day before
the exam:

1. Each topic needs time between a minimum and a maximum (config): the less
   it is mastered, the more time. A topic whose lesson the student has read
   needs only practice time.
2. Priority = PYQ weight x (1 - mastery).
3. If the needed time does not fit, every topic's time is first reduced toward
   its minimum; if even the minimums do not fit, topics are dropped, lowest
   priority first, but never a topic that a kept topic needs as a prerequisite.
   The plan lists what was dropped.
4. Order: a topic comes only after all its prerequisites; among the topics
   ready to study, the most urgent comes first: its own priority, or that of a
   topic that needs it if higher, so an important topic's prerequisites come
   early (the trace's weakest topic can be put first with `first`).
5. Days are filled in that order, never past the daily hours; a topic's
   learning comes before its practice, and a task can continue the next day,
   but never in a piece shorter than PLAN_MIN_TASK_MINUTES (the rest of such a
   day is left free).

The plan is recalculated from the current mastery whenever the student opens it,
so it follows every practice answer.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from preppath import config

LEARN, PRACTICE = "learn", "practice"


@dataclass
class PlanTopic:
    topic_id: str
    name: str
    weight: float  # blended PYQ weight
    prerequisites: list[str]
    study_order: int


@dataclass
class Task:
    topic_id: str
    name: str
    kind: str  # learn or practice
    minutes: int


@dataclass
class Day:
    day: date
    tasks: list[Task] = field(default_factory=list)

    @property
    def minutes(self) -> int:
        return sum(t.minutes for t in self.tasks)


@dataclass
class Plan:
    days: list[Day]
    dropped: list[str]  # topic names, highest priority first
    minutes_needed: int  # before any shortening
    minutes_available: int
    note: str = ""  # why there is no plan, or that times were shortened


def make_plan(topics: list[PlanTopic], mastery: dict[str, float], today: date, exam: date,
              daily_hours: float, lessons_read: set[str] = frozenset(), first: str | None = None,
              day_hours: dict[date, float] | None = None) -> Plan:
    """`day_hours` changes the hours of single days (such as "today I have 4 hours",
    or 0 for a day off); every other day has `daily_hours`."""
    days = (exam - today).days
    if days <= 0:
        return Plan([], [], 0, 0, "The exam date is today or has passed, so there is nothing to plan.")
    daily = int(round(daily_hours * 60))
    if daily <= 0:
        return Plan([], [], 0, 0, "Set at least some study time per day to get a plan.")
    changed = {d: int(round(max(h, 0.0) * 60)) for d, h in (day_hours or {}).items()}
    capacity = [changed.get(today + timedelta(days=n), daily) for n in range(days)]
    available = sum(capacity)
    by_id = {t.topic_id: t for t in topics}
    priority = {t.topic_id: t.weight * (1 - mastery.get(t.topic_id, 0.0)) for t in topics}
    need = {t.topic_id: _need(mastery.get(t.topic_id, 0.0)) for t in topics}
    needed = sum(need.values())

    # Filling the days never splits off a piece shorter than PLAN_MIN_TASK_MINUTES, which can
    # leave a few minutes of a day unused. If some minutes then do not fit, plan again with
    # that much less time (a few rounds at most).
    budget = available
    for _ in range(10):
        kept, minutes, note = _times(topics, priority, need, budget)
        order = _order([by_id[tid] for tid in kept], priority, first)
        tasks = []
        for topic in order:
            total = minutes[topic.topic_id]
            learn = 0 if topic.topic_id in lessons_read else int(round(total * config.LEARN_SHARE))
            if learn:
                tasks.append(Task(topic.topic_id, topic.name, LEARN, learn))
            tasks.append(Task(topic.topic_id, topic.name, PRACTICE, total - learn))
        filled, unplaced = _fill(tasks, today, capacity, daily)
        if not unplaced or budget <= 0:
            break
        budget = max(budget - unplaced, 0)
    if unplaced:
        note = (note + " " if note else "") + f"The last {unplaced} minutes of the plan do not fit before the exam."
    dropped = sorted((by_id[tid] for tid in set(by_id) - kept), key=lambda t: -priority[t.topic_id])
    return Plan(filled, [t.name for t in dropped], needed, available, note)


def _times(topics: list[PlanTopic], priority: dict[str, float], need: dict[str, int],
           budget: int) -> tuple[set[str], dict[str, int], str]:
    """The topics kept, their minutes and a note, for this many minutes in all."""
    kept = {t.topic_id for t in topics}
    shrink, note = 1.0, ""
    needed = sum(need.values())
    if needed > budget:
        least = len(kept) * config.TOPIC_MIN_MINUTES
        if least <= budget:  # shorten every topic toward its minimum
            extra = needed - least
            shrink = (budget - least) / extra if extra else 1.0
            note = "Time is short, so every topic gets less time than it needs."
        else:
            kept = _drop_until_fits(topics, priority, budget)
            shrink = 0.0
            note = "Time is too short for every topic, so some are dropped (listed below)."
    minutes = {tid: int(config.TOPIC_MIN_MINUTES + (need[tid] - config.TOPIC_MIN_MINUTES) * shrink)
               for tid in kept}
    return kept, minutes, note


def _need(m: float) -> int:
    low, high = config.TOPIC_MIN_MINUTES, config.TOPIC_MAX_MINUTES
    return int(round(low + (high - low) * (1 - min(max(m, 0.0), 1.0))))


def _drop_until_fits(topics: list[PlanTopic], priority: dict[str, float], available: int) -> set[str]:
    kept = {t.topic_id for t in topics}
    needed_by = {t.topic_id: {o.topic_id for o in topics if t.topic_id in o.prerequisites} for t in topics}
    while kept and len(kept) * config.TOPIC_MIN_MINUTES > available:
        # only a topic that no kept topic needs can go
        free = [tid for tid in kept if not (needed_by[tid] & kept)]
        kept.remove(min(free, key=lambda tid: priority[tid]))
    return kept


def _order(topics: list[PlanTopic], priority: dict[str, float], first: str | None) -> list[PlanTopic]:
    ids = {t.topic_id for t in topics}
    urgency = _urgency(topics, priority)
    placed, order = set(), []
    remaining = list(topics)
    while remaining:
        ready = [t for t in remaining if all(p in placed or p not in ids for p in t.prerequisites)]
        if not ready:  # a loop: the reviewed graph never has one, but never hang
            ready = remaining
        best = min(ready, key=lambda t: (t.topic_id != first, -urgency[t.topic_id], t.study_order))
        order.append(best)
        placed.add(best.topic_id)
        remaining.remove(best)
    return order


def _urgency(topics: list[PlanTopic], priority: dict[str, float]) -> dict[str, float]:
    """A topic's priority, raised to that of any topic that needs it (directly or
    not), so the prerequisites of an important topic are studied early."""
    needed_by = {t.topic_id: [o.topic_id for o in topics if t.topic_id in o.prerequisites] for t in topics}
    found: dict[str, float] = {}

    def value(tid: str, path: frozenset) -> float:
        if tid not in found:
            later = [value(d, path | {tid}) for d in needed_by[tid] if d not in path]
            found[tid] = max([priority[tid], *later])
        return found[tid]

    return {t.topic_id: value(t.topic_id, frozenset()) for t in topics}


def _fill(tasks: list[Task], today: date, capacity: list[int], daily: int) -> tuple[list[Day], int]:
    """The days with their tasks, and the minutes that did not fit. capacity[n] is
    the minutes of day n (the usual daily minutes unless that day was changed)."""
    plan = [Day(today + timedelta(days=n)) for n in range(len(capacity))]
    smallest = min(config.PLAN_MIN_TASK_MINUTES, daily)
    index = unplaced = 0
    for task in tasks:
        left = task.minutes
        while left > 0:
            if index >= len(plan):
                unplaced += left
                break
            room = capacity[index] - plan[index].minutes
            if room <= 0:  # a full day, or a day off
                index += 1
                continue
            part = min(left, room)
            if 0 < left - part < smallest and left - smallest >= smallest:
                part = left - smallest  # leave a piece worth doing for the next day
            if plan[index].tasks and part < min(smallest, left):  # too little room left today
                index += 1  # (an empty day always takes what fits, so a task moves on)
                continue
            plan[index].tasks.append(Task(task.topic_id, task.name, task.kind, part))
            left -= part
    return [d for d in plan if d.tasks], unplaced
