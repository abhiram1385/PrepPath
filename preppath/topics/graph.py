"""A course's topics and their prerequisites (our own code, no graph library).

A topic's prerequisites are topics a student should know first. The links form
a directed graph that must have no loops ("A needs B needs A"): a loop has no
sensible study order, so it is reported and refused.

The graph lives in one JSON file per course under data/topics/. Drafts may have
problems; the owner fixes them on the review page, which only saves a graph
without problems.
"""

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from preppath.files import replace_file

ID_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class GraphError(ValueError):
    """The graph has problems; the message lists them."""


@dataclass
class Topic:
    topic_id: str  # short and stable, e.g. "infiltration-indices"
    name: str
    unit: str  # the syllabus unit it belongs to
    description: str  # one sentence
    prerequisites: list[str] = field(default_factory=list)  # topic IDs
    lectures: list[str] = field(default_factory=list)  # file names that teach it
    reviewed: bool = False  # set by the owner on the review page


@dataclass
class TopicGraph:
    course_code: str
    topics: list[Topic]
    source: str = ""  # how the graph was made, e.g. "draft by <model> on <date>"
    notes: list[str] = field(default_factory=list)  # warnings from the draft

    def by_id(self) -> dict[str, Topic]:
        return {topic.topic_id: topic for topic in self.topics}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "TopicGraph":
        return cls(
            course_code=data["course_code"],
            topics=[Topic(**topic) for topic in data["topics"]],
            source=data.get("source", ""),
            notes=list(data.get("notes", [])),
        )


def slug(text: str) -> str:
    """A topic ID from a name: lower case words joined by hyphens."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return "-".join(words)[:60].strip("-")


def problems(graph: TopicGraph) -> list[str]:
    """Everything that stops the graph from being used, in plain words."""
    found = []
    seen = set()
    for topic in graph.topics:
        if not ID_PATTERN.fullmatch(topic.topic_id):
            found.append(f"Topic ID {topic.topic_id!r} must be lower case words joined by hyphens.")
        if topic.topic_id in seen:
            found.append(f"Topic ID {topic.topic_id!r} is used twice.")
        seen.add(topic.topic_id)
        if not topic.name.strip():
            found.append(f"Topic {topic.topic_id!r} has no name.")
        if not topic.unit.strip():
            found.append(f"Topic {topic.topic_id!r} has no unit.")
    for topic in graph.topics:
        for prerequisite in topic.prerequisites:
            if prerequisite == topic.topic_id:
                found.append(f"Topic {topic.topic_id!r} lists itself as a prerequisite.")
            elif prerequisite not in seen:
                found.append(f"Topic {topic.topic_id!r} needs unknown topic {prerequisite!r}.")
    loop = find_cycle(graph.topics)
    if loop:
        found.append("Prerequisite loop: " + " -> ".join(loop) + ". Remove one of these links.")
    return found


def find_cycle(topics: list[Topic]) -> list[str] | None:
    """One prerequisite loop as [a, b, ..., a], or None if there is none.

    Depth-first search with three states: not visited, on the current path, and
    finished. Meeting a topic that is still on the current path means the path
    has come back to it: that is a loop. Unknown IDs and self-links are left to
    problems(), so they are skipped here.
    """
    needs = {t.topic_id: [p for p in t.prerequisites if p != t.topic_id] for t in topics}
    finished, on_path = set(), []
    for start in needs:
        if start in finished:
            continue
        # Each stack entry: a topic and an iterator over its prerequisites.
        stack = [(start, iter(needs[start]))]
        on_path.append(start)
        while stack:
            current, remaining = stack[-1]
            following = next((p for p in remaining if p in needs and p not in finished), None)
            if following is None:
                stack.pop()
                on_path.pop()
                finished.add(current)
            elif following in on_path:
                return on_path[on_path.index(following):] + [following]
            else:
                stack.append((following, iter(needs[following])))
                on_path.append(following)
    return None


def study_order(graph: TopicGraph) -> list[str]:
    """Topic IDs with every prerequisite before the topics that need it.

    Kahn's method: repeatedly take a topic whose prerequisites are all placed.
    Among ready topics, the one listed first in the graph goes first, so the
    order follows the syllabus where the links allow it.
    """
    found = problems(graph)
    if found:
        raise GraphError(" ".join(found))
    position = {t.topic_id: i for i, t in enumerate(graph.topics)}
    waiting = {t.topic_id: set(t.prerequisites) for t in graph.topics}
    order = []
    while waiting:
        ready = sorted((tid for tid, needs in waiting.items() if not needs), key=position.get)
        placed = ready[0]  # never empty: problems() found no loop
        order.append(placed)
        del waiting[placed]
        for needs in waiting.values():
            needs.discard(placed)
    return order


def load(path: Path) -> TopicGraph:
    return TopicGraph.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def save(graph: TopicGraph, path: Path, allow_problems: bool = False) -> None:
    """Write the graph. Refused if it has problems, unless this is a draft."""
    if not allow_problems:
        found = problems(graph)
        if found:
            raise GraphError(" ".join(found))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(graph.to_dict(), indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    replace_file(temporary, path)
