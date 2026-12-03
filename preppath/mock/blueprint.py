"""The blueprint of a mock paper: what the real papers look like (our own code, no LLM).

From the reviewed past papers of one exam (midsem or endsem):

- **Sections, marks and time** come from the papers' headers ("Total Marks 70,
  Duration: 2 hours", "Part-I"). An exam written in parts (the endsem's Part I
  and Part II) gets one section per part, each with its own time; the newest
  paper of each part is its template.
- **Question pattern**: each section repeats its template paper's questions in
  order, with their marks and kind: TRUE/FALSE (an objective question whose
  answer key is TRUE or FALSE), options (other objective questions; more than
  one correct where the paper says "option(s)"), numerical (long ones in parts)
  or theory (explain or derive; self-marked). If the file holds only some of a
  section's marks (the endsem Part II file holds 20 of 70), the pattern repeats
  until the section's marks are reached.
- **Negative marking** where the header says so; it applies to TRUE/FALSE.
- **Scope**: which topics each exam covers. The draft puts a topic in the exam
  whose papers gave it most marks; a topic no paper tested goes with the other
  topics of its syllabus unit (or the topic before it). The owner confirms it.
- **Topic marks**: each topic's share of the exam's past marks, blended toward
  an equal share as the PYQ weights are (config.PYQ_BLEND_PAPERS), so a topic in
  scope that no paper tested still gets some marks. Slots, largest first, go to
  the topic furthest below its share.
- **Warning** when the exam has fewer than MOCK_MIN_PAPERS papers.
"""

import itertools
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from preppath import config
from preppath.files import replace_file
from preppath.topics.graph import TopicGraph
from preppath.topics.papers import Paper, Question, total_marks

TRUEFALSE, OPTIONS, NUMERICAL, THEORY = "truefalse", "options", "numerical", "theory"
KINDS = (TRUEFALSE, OPTIONS, NUMERICAL, THEORY)
NOT_IN_MOCK = "none"

DURATION = re.compile(r"(?:duration|time)\s*[:=]?\s*(\d{1,3}(?:\.\d+)?)\s*(min(?:ute)?s?|h(?:ou)?rs?)\b", re.I)
PART = re.compile(r"\bpart\s*[-–]?\s*(i{1,3}|[1-3])\b", re.I)
ROMAN = {"1": "I", "2": "II", "3": "III"}


@dataclass
class PaperHeader:
    drive_id: str
    exam_type: str
    year: str
    file_name: str
    part: str  # "I", "II" or "" for a paper in one part
    marks: float | None  # as printed
    minutes: int | None
    negative: bool  # the header announces negative marking
    multiple: bool  # objective questions may have more than one correct option

    @property
    def label(self) -> str:
        return f"{self.exam_type} {self.year}" + (f" Part {self.part}" if self.part else "")


@dataclass
class ObservedQuestion:
    """A reviewed past-paper question, as the blueprint needs it."""

    drive_id: str
    exam_type: str
    number: str
    kind: str  # one of KINDS
    marks: float
    topic_ids: list[str]


@dataclass
class Section:
    name: str  # "Part I", or "Paper" for an exam in one part
    marks: float
    minutes: int
    negative: bool
    multiple: bool
    template: str  # the paper it follows, e.g. "endsem 2025 Part I"
    observed_marks: float  # marks of that paper's questions found in its file


@dataclass
class Slot:
    slot_id: str  # "midsem-p-1", "endsem-i-3"
    section: str
    kind: str
    marks: float
    parts: int  # numerical parts (1 for other kinds)
    multiple: bool
    negative: bool
    topic_id: str


@dataclass
class Blueprint:
    course_code: str
    exam_type: str
    sections: list[Section]
    slots: list[Slot]
    topic_marks: dict[str, float]  # target marks per topic in scope
    papers: list[str]  # the papers it rests on (labels)
    warning: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def marks(self) -> float:
        return sum(s.marks for s in self.sections)

    @property
    def minutes(self) -> int:
        return sum(s.minutes for s in self.sections)


def header(paper: Paper) -> PaperHeader:
    """What a paper's first page says about it."""
    first = paper.pages[0] if paper.pages else ""
    duration = DURATION.search(first)
    minutes = None
    if duration:
        value = float(duration.group(1))
        minutes = int(round(value * 60 if duration.group(2).lower().startswith("h") else value))
    part = PART.search(first)
    whole = paper.text().lower()
    return PaperHeader(paper.drive_id, paper.exam_type, paper.year, paper.file_name,
                       ROMAN.get(part.group(1), part.group(1).upper()) if part else "",
                       total_marks(first), minutes, "negative marking" in first.lower(),
                       "option(s)" in whole)


def observed(questions: list[Question]) -> list[ObservedQuestion]:
    """The reviewed questions with marks, each with its mock kind."""
    found = []
    for q in questions:
        if not q.reviewed or not q.marks:
            continue
        if q.type == "objective":
            kind = TRUEFALSE if q.solution.strip().upper() in ("TRUE", "FALSE") else OPTIONS
        elif q.type == "numerical":
            kind = NUMERICAL
        else:  # theory and derivation: written answers, self-marked
            kind = THEORY
        found.append(ObservedQuestion(q.drive_id, q.exam_type, q.number, kind, float(q.marks),
                                      list(q.topic_ids)))
    return found


def draft_scope(topic_graph: TopicGraph, questions: list[ObservedQuestion],
                exams: tuple[str, ...] = config.MOCK_EXAMS) -> dict[str, str]:
    """Topic ID -> the exam whose mock covers it (a draft for the owner)."""
    marks = {t.topic_id: dict.fromkeys(exams, 0.0) for t in topic_graph.topics}
    for q in questions:
        if q.exam_type not in exams:
            continue
        for tid in q.topic_ids:
            if tid in marks:
                marks[tid][q.exam_type] += q.marks / len(q.topic_ids)
    scope = {tid: max(exams, key=lambda e: (m[e], -exams.index(e)))
             for tid, m in marks.items() if any(m.values())}
    for i, topic in enumerate(topic_graph.topics):
        if topic.topic_id in scope:
            continue
        same_unit = [scope[t.topic_id] for t in topic_graph.topics
                     if t.unit == topic.unit and t.topic_id in scope]
        counts = {e: same_unit.count(e) for e in exams}
        best = max(counts.values()) if same_unit else 0
        leaders = [e for e in exams if counts[e] == best] if best else []
        if len(leaders) == 1:
            scope[topic.topic_id] = leaders[0]
            continue
        earlier = [scope[t.topic_id] for t in topic_graph.topics[:i] if t.topic_id in scope]
        scope[topic.topic_id] = earlier[-1] if earlier else exams[0]
    return {t.topic_id: scope[t.topic_id] for t in topic_graph.topics}


def build(course_code: str, exam_type: str, topic_graph: TopicGraph, headers: list[PaperHeader],
          questions: list[ObservedQuestion], scope: dict[str, str], available: set[str]) -> Blueprint:
    """The blueprint of one exam's mock paper. `available`: topics with material to write
    questions from (a topic in scope without it gets no questions and is named in the notes)."""
    papers = sorted((h for h in headers if h.exam_type == exam_type), key=lambda h: (h.part, h.year))
    notes: list[str] = []
    if not papers:
        return Blueprint(course_code, exam_type, [], [], {}, [],
                         f"There is no reviewed {exam_type} paper, so no mock {exam_type} can be made.")
    sections, slots = [], []
    for part, group in itertools.groupby(papers, key=lambda h: h.part):
        template = list(group)[-1]  # the newest paper of this part
        rows = [q for q in questions if q.drive_id == template.drive_id]
        name = f"Part {part}" if part else "Paper"
        found = sum(q.marks for q in rows)
        marks = template.marks or found
        if not rows or not marks:
            notes.append(f"{template.label}: no reviewed questions with marks, so this section is left out.")
            continue
        if template.minutes is None:
            notes.append(f"{template.label}: the header gives no time limit; set to 3 minutes a mark.")
        minutes = template.minutes or int(round(3 * marks))
        if found < marks:
            notes.append(f"{template.label}: the file holds {found:g} of its {marks:g} marks; "
                         "the rest of the section repeats that pattern.")
        sections.append(Section(name, marks, minutes, template.negative, template.multiple, template.label, found))
        for n, (kind, value) in enumerate(_pattern(rows, marks), start=1):
            slots.append(Slot(f"{exam_type}-{(part or 'p').lower()}-{n}", name, kind, value,
                              _parts(kind, value), template.multiple and kind == OPTIONS,
                              template.negative and kind == TRUEFALSE, ""))

    in_scope = [t.topic_id for t in topic_graph.topics if scope.get(t.topic_id) == exam_type]
    missing = [tid for tid in in_scope if tid not in available]
    if missing:
        notes.append("No material to write questions from, so not in the mock: " + ", ".join(missing) + ".")
    usable = [tid for tid in in_scope if tid in available]
    targets = _targets(usable, [q for q in questions if q.exam_type == exam_type],
                       len({h.drive_id for h in papers}), sum(s.marks for s in slots))
    _assign(slots, targets, usable)
    count = len({h.drive_id for h in papers})
    warning = ""
    if count < config.MOCK_MIN_PAPERS:
        warning = (f"This mock follows only {count} past {exam_type} paper{'s' if count != 1 else ''} "
                   f"({'; '.join(h.label for h in papers)}), so its marks split and topics may differ "
                   "from your exam.")
    return Blueprint(course_code, exam_type, sections, slots, {t: round(v, 2) for t, v in targets.items()},
                     [h.label for h in papers], warning, notes)


def _pattern(rows: list[ObservedQuestion], marks: float) -> list[tuple[str, float]]:
    """The template's (kind, marks) in order, repeated until the section's marks."""
    pattern, total = [], 0.0
    for row in itertools.cycle(rows):
        if total >= marks - 1e-9:
            break
        value = min(row.marks, marks - total)
        pattern.append((row.kind, round(value, 2)))
        total += value
    return pattern


def _parts(kind: str, marks: float) -> int:
    if kind != NUMERICAL:
        return 1
    two, three = config.MOCK_PARTS_MARKS
    return 3 if marks >= three else 2 if marks >= two else 1


def _targets(topic_ids: list[str], questions: list[ObservedQuestion], papers: int,
             total: float) -> dict[str, float]:
    """Target marks per topic: past marks share blended toward equal (like the PYQ weights)."""
    if not topic_ids:
        return {}
    marks = dict.fromkeys(topic_ids, 0.0)
    for q in questions:
        for tid in q.topic_ids:
            if tid in marks:
                marks[tid] += q.marks / len(q.topic_ids)
    seen = sum(marks.values())
    blend, equal = config.PYQ_BLEND_PAPERS, 1 / len(topic_ids)
    shares = {}
    for tid in topic_ids:
        raw = marks[tid] / seen if seen else equal
        shares[tid] = (papers * raw + blend * equal) / (papers + blend) if papers + blend else equal
    return {tid: shares[tid] * total for tid in topic_ids}


def _assign(slots: list[Slot], targets: dict[str, float], order: list[str]) -> None:
    """Largest slots first. Each goes to a topic with the fewest questions of its kind
    in its section so far (so one section's TRUE/FALSE items cover different topics),
    and among those to the topic furthest below its target marks."""
    if not targets:
        return
    given = dict.fromkeys(targets, 0.0)
    same: dict[tuple, int] = {}
    position = {tid: i for i, tid in enumerate(order)}
    for slot in sorted(slots, key=lambda s: -s.marks):
        best = max(targets, key=lambda tid: (-same.get((slot.section, slot.kind, tid), 0),
                                             targets[tid] - given[tid], -position[tid]))
        slot.topic_id = best
        given[best] += slot.marks
        same[(slot.section, slot.kind, best)] = same.get((slot.section, slot.kind, best), 0) + 1


# ------------------------------------------------------------------ saved file

@dataclass
class MockSetup:
    """data/mock/<course>/blueprint.json: what the blueprints are built from, the
    owner-confirmed scope and the blueprints themselves."""

    course_code: str
    headers: list[PaperHeader]
    questions: list[ObservedQuestion]
    scope: dict[str, str]  # topic ID -> exam, or NOT_IN_MOCK
    available: list[str]
    blueprints: dict[str, Blueprint]
    reviewed: bool = False  # the owner accepted the scope

    def rebuilt(self, topic_graph: TopicGraph, scope: dict[str, str] | None = None) -> "MockSetup":
        scope = dict(self.scope if scope is None else scope)
        blueprints = {exam: build(self.course_code, exam, topic_graph, self.headers, self.questions,
                                  scope, set(self.available)) for exam in config.MOCK_EXAMS}
        return MockSetup(self.course_code, self.headers, self.questions, scope, self.available,
                         blueprints, self.reviewed)


def setup_file(course_code: str) -> Path:
    return config.MOCK_DIR / course_code / "blueprint.json"


def save_setup(setup: MockSetup, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(setup), indent=1, ensure_ascii=False), encoding="utf-8")
    replace_file(temporary, path)


def load_setup(path: Path) -> MockSetup:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    blueprints = {}
    for exam, b in data["blueprints"].items():
        blueprints[exam] = Blueprint(**{**b, "sections": [Section(**s) for s in b["sections"]],
                                        "slots": [Slot(**s) for s in b["slots"]]})
    return MockSetup(data["course_code"], [PaperHeader(**h) for h in data["headers"]],
                     [ObservedQuestion(**q) for q in data["questions"]], data["scope"], data["available"],
                     blueprints, data.get("reviewed", False))
