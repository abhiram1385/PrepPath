"""The tools agentic Ask may call (Phase 10), and our own code that runs them.

Gemini only asks for a tool; this module decides what that means. The course is
fixed by the page, never by Gemini. Every input from Gemini is data: queries and
expressions are cut to a length, topics are matched against the published list,
and expressions go only through our restricted calculator (preppath/practice/calc.py),
never run as code. Text in a result is quoted like a passage (prompt._quote), so a
course page cannot pose as instructions.

New passages (from a second search, or the past papers) are numbered after the
ones the model already has, so they are cited and checked like any passage.

The declarations are plain JSON-schema dicts; preppath/chat/llm.py turns them into
Gemini's types, so this module needs no Gemini library and is tested without one.
"""

import difflib
from dataclasses import dataclass, field

from preppath import config
from preppath.chat.prompt import _quote
from preppath.chat.search import RERANKED, Passage
from preppath.practice import calc

SEARCH = "search_course"
CALCULATE = "calculate"
PAST_PAPERS = "past_papers"
PAST_PAPERS_PATH = "PrepPath past papers"  # Passage.path; no Drive file behind it


@dataclass
class PastPapersPassage(Passage):
    """The course's past-paper questions on one topic, written by PrepPath from the
    published questions, not a page of a file."""

    @property
    def link(self) -> str:
        return ""

    @property
    def source(self) -> str:
        return f"PrepPath past papers: {self.heading}"


@dataclass
class ToolResult:
    """What one tool call gave: the response for Gemini, any new passages (already
    numbered from `first_number` in the response), and a short line for the student."""

    name: str
    response: dict
    passages: list[Passage] = field(default_factory=list)
    step: str = ""


def declarations(topic_names: list[str]) -> list[dict]:
    """The three tools, as JSON-schema declarations. past_papers is left out when the
    course has no published topics."""
    tools = [
        {"name": SEARCH,
         "description": "Search this course's material again, for pages the passages you have do not "
                        "cover: a table, a constant, a formula or a solved example. Give a short query in "
                        f"the course's words. Returns up to {config.AGENT_SEARCH_PASSAGES} new numbered "
                        "passages, which you cite like the others.",
         "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        {"name": CALCULATE,
         "description": "Work out an arithmetic expression exactly, e.g. '(20 + 1) / 4', "
                        "'1 - (1 - 1/25)^10' or 'sqrt(2 * 9.81 * 3.5)'. Use it for every numerical step "
                        "instead of doing arithmetic yourself. Numbers, + - * / ^, brackets, pi, e and "
                        "sqrt, exp, log (natural), ln, log10, sin, cos, tan, asin, acos, atan, abs, min, max.",
         "parameters": {"type": "object", "properties": {"expression": {"type": "string"}},
                        "required": ["expression"]}},
    ]
    if topic_names:
        tools.append(
            {"name": PAST_PAPERS,
             "description": "The course's past exam questions on one topic, with year, exam and marks. Use it "
                            "when the student asks what was asked before or how a topic is examined.",
             "parameters": {"type": "object", "properties": {"topic": {"type": "string", "enum": list(topic_names)}},
                            "required": ["topic"]}})
    return tools


class Tools:
    """Runs the tools for one question in one course."""

    def __init__(self, searcher, course_code: str, mode: str = RERANKED,
                 topics: list[dict] = (), questions: list[dict] = (), given: list[Passage] = ()):
        """topics and questions: the published rows (questions: past-paper ones are used).
        given: the passages the model already has; a search never repeats them."""
        self.searcher, self.course_code, self.mode = searcher, course_code, mode
        self.topics = [t for t in topics if t.get("course_code", course_code) == course_code]
        self.questions = [q for q in questions if q.get("source") == "pyq"
                          and q.get("course_code", course_code) == course_code]
        self.seen = {p.chunk_id for p in given}

    def topic_names(self) -> list[str]:
        return [t.get("name") or t["topic_id"] for t in self.topics]

    def declarations(self) -> list[dict]:
        return declarations(self.topic_names())

    def run(self, name: str, args, first_number: int) -> ToolResult:
        """One tool call. Never raises for bad input: Gemini gets the error to correct."""
        args = args if isinstance(args, dict) else {}
        if name == SEARCH:
            return self.search(args.get("query"), first_number)
        if name == CALCULATE:
            return self.calculate(args.get("expression"))
        if name == PAST_PAPERS and self.topics:
            return self.past_papers(args.get("topic"), first_number)
        return ToolResult(name, {"error": f"There is no tool called {str(name)[:40]!r}."})

    def search(self, query, first_number: int) -> ToolResult:
        if not isinstance(query, str) or not query.strip():
            return ToolResult(SEARCH, {"error": "Give a search query."})
        query = " ".join(query.split())[: config.AGENT_QUERY_CHARS]
        step = f"Searched again: {_short(query)}"
        try:
            found = self.searcher.search(query, self.course_code, self.mode,
                                         limit=config.CHAT_PASSAGES + config.AGENT_SEARCH_PASSAGES)
        except Exception as error:  # noqa: BLE001 - a failed search must not stop the answer
            return ToolResult(SEARCH, {"error": f"The search failed ({type(error).__name__})."}, step=step)
        new = [p for p in found if p.chunk_id not in self.seen][: config.AGENT_SEARCH_PASSAGES]
        self.seen.update(p.chunk_id for p in new)
        if not new:
            return ToolResult(SEARCH, {"passages": [], "note": "No new passages: the material found is "
                                       "already in your passages."}, step=step)
        return ToolResult(SEARCH, {"passages": _numbered(new, first_number)}, new, step)

    def calculate(self, expression) -> ToolResult:
        if not isinstance(expression, str) or not expression.strip():
            return ToolResult(CALCULATE, {"error": "Give an expression."})
        expression = expression.strip()
        try:
            value = calc.evaluate(expression)
        except calc.CalcError as error:
            return ToolResult(CALCULATE, {"error": _quote(str(error))[:300]})
        value = float(f"{value:.10g}")
        return ToolResult(CALCULATE, {"result": value}, step=f"Calculated: {_short(expression)} = {value:.6g}")

    def past_papers(self, topic, first_number: int) -> ToolResult:
        found = self.match_topic(topic)
        if found is None:
            return ToolResult(PAST_PAPERS, {"error": "Unknown topic. Use one of: " + "; ".join(self.topic_names())})
        name = found.get("name") or found["topic_id"]
        rows = [q for q in self.questions if found["topic_id"] in (q.get("topic_ids") or [])]
        rows.sort(key=lambda q: (str(q.get("year", "")), q.get("exam_type", ""), str(q.get("number", ""))),
                  reverse=True)
        step = f"Past papers: {_short(name)}"
        if not rows:
            return ToolResult(PAST_PAPERS, {"passages": [], "note": f"No past-paper question on {name}."}, step=step)
        lines = [f"Past-paper questions on {name} in {self.course_code} ({len(rows)} in all, newest first):"]
        for q in rows[: config.AGENT_PAST_PAPERS]:
            text = " ".join(str(q.get("text", "")).split())
            if len(text) > config.AGENT_PAST_PAPER_CHARS:
                text = text[: config.AGENT_PAST_PAPER_CHARS].rstrip() + "…"
            marks = q.get("marks")
            marks = f", {float(marks):g} marks" if marks not in (None, "") else ""
            lines.append(f"- {q.get('exam_type', '')} {q.get('year', '')}, question {q.get('number', '')}{marks}: {text}")
        passage = PastPapersPassage(chunk_id=f"past-papers-{self.course_code}-{found['topic_id']}",
                                    path=PAST_PAPERS_PATH, name="PrepPath past papers", page=0,
                                    heading=name, text="\n".join(lines), drive_id="")
        return ToolResult(PAST_PAPERS, {"passages": _numbered([passage], first_number)}, [passage], step)

    def match_topic(self, topic) -> dict | None:
        """A published topic by name or id, ignoring case; else the closest name."""
        if not isinstance(topic, str) or not topic.strip():
            return None
        wanted = " ".join(topic.split()).lower()[:200]
        for t in self.topics:
            if wanted in (str(t.get("name", "")).lower(), str(t["topic_id"]).lower()):
                return t
        names = {str(t.get("name", "")).lower(): t for t in self.topics}
        close = difflib.get_close_matches(wanted, list(names), n=1, cutoff=0.75)
        return names[close[0]] if close else None


def _numbered(passages: list[Passage], first_number: int) -> list[dict]:
    return [{"number": number, "source": _quote(p.source), "text": _quote(p.passage_text())}
            for number, p in enumerate(passages, start=first_number)]


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= config.AGENT_STEP_CHARS else text[: config.AGENT_STEP_CHARS - 1].rstrip() + "…"
