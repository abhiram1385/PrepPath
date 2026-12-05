"""One doubt, from question to answer (our own code).

    rewrite follow-up -> search (plus the previous answer's pages and the course
    facts) -> answer with the LLM -> check citations -> label the reply

The model answers like a tutor who has read the course material (owner's decision,
2026-12-04): from the passages first, citing them; what the passages do not cover
goes in a paragraph marked "Beyond your course material:"; a question on the
course's subject that the material does not cover at all gets a general answer
labelled "Not from your course material" (kind GENERAL); only off-topic questions
and requests to do graded work are refused. An answer with no valid citation is
shown as a general answer, never as one from the material.

A follow-up gets the previous answer and its pages along with the new search, and
the answer is also given the conversation before it (the last three questions and
answers; error replies are left out, so a busy model does not lose the thread). A
follow-up that only asks to explain the previous answer again ("more simply")
uses just those pages, with no new search; one that asks for an example also
searches, so a solved example from the course can be used.

Agentic Ask (Phase 10, config.AGENT_ENABLED): after the same first search, the
model may call our tools (preppath/chat/tools.py: search the course again,
calculate, past papers) and decide again after each result, for at most
config.AGENT_MAX_STEPS tool turns; the turn after that has the tools switched off,
so it must answer. New passages join the answer's numbered passages, so the
citation check and the sources work as before. Each tool used gives a short step
for the line under the answer. Switched off, Ask is exactly as before.

Without an LLM (not allowed yet, or no key) the reply lists the best-matching
pages instead of an answer, so the chat still helps and nothing is sent away.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from preppath import config
from preppath.chat import citations, prompt
from preppath.chat.facts import FACTS_PATH
from preppath.chat.llm import LLMError
from preppath.chat.search import RERANKED, Passage, is_supported, support_score
from preppath.chat.tools import PAST_PAPERS_PATH, Tools

WRITTEN = (FACTS_PATH, PAST_PAPERS_PATH)  # passages PrepPath wrote, not pages of the material

ANSWER, REFUSAL, PAGES, ERROR = "answer", "refusal", "pages", "error"
GENERAL = "general"  # an answer that is not from the course material, labelled as such
# Pages read by OCR or with little text may have equations or diagrams wrong.
CHECK_PAGE_FLAGS = ("ocr", "garbled", "little_text", "empty")
FOLLOW_UP = re.compile(r"^(and|also|what about|how about|why|so)\b|\b(it|its|this|that|these|those|they|them)\b", re.I)
# Without the model's rewrite: a short message asking to explain the previous answer again.
AGAIN_RULE = re.compile(
    r"\b(simpl(er|y|e words)|easier|example|elaborate|clarify|rephrase|step by step|in other words"
    r"|explain (it|this|that) (again|more)|what do you mean|(don'?t|did ?n'?t|do not) (understand|get))\b",
    re.I,
)
BOLD = re.compile(r"\*\*|^#{1,6}[ \t]+", re.M)  # Markdown bold and heading marks
STAR_BULLET = re.compile(r"^([ \t]*)\*[ \t]+", re.M)  # "* item" becomes "- item"
# *word* emphasis; not a * between numbers or names ("a * b", "2*3", "x*y*z").
ITALIC = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")


# "Using the calculate tool:" and the like (seen on the deployed app, 2026-12-05, in an
# answer that had used no tool). The grey steps line is the only record of tool use, so
# talk about tools is taken out of the answer, used or not. A phrase ("using the
# calculate tool") is cut out; a sentence about what the AI did ("I used the
# search_course tool to find the table.") is left out whole. The word "tool" must be
# there, so "Using a calculator, …" stays.
TOOL_NAME = (r"`?(?:calculate|calculator|calculation|search_course|search|past_papers"
             r"|past[ -]papers?)`?[ \t]+tools?\b")
TOOL_TALK = re.compile(
    r"[ \t]*\(?\b(?:using|with|via|through|by (?:calling|using))[ \t]+(?:the[ \t]+|a[ \t]+|my[ \t]+)?"
    + TOOL_NAME + r"\)?[ \t]*([:,]?)[ \t]*(\w?)",
    re.I,
)
TOOL_SENTENCE = re.compile(
    r"(?:(?<=^)|(?<=[.!?:][ \t]))[ \t]*(?:I|Let me|We)[ \t]+(?:used|called|will use|can use|am using|use|call)"
    r"[ \t]+[^.!?\n]*?\btools?\b[^.!?\n]*(?:[.!?:]|$)[ \t]*",
    re.I | re.M,
)


def without_tool_talk(text: str) -> str:
    """The answer without phrases about the tools it used or did not use."""
    text = TOOL_SENTENCE.sub("", text)

    def cut(match: re.Match) -> str:
        line_start = match.start() == 0 or match.string[match.start() - 1] == "\n"
        if line_start:
            return match.group(2).upper()
        return (match.group(1) + " " if match.group(1) else " ") + match.group(2)
    text = TOOL_TALK.sub(cut, text)
    text = re.sub(r"^[ \t]*[:,]?[ \t]*\n(?=[ \t]*\n)", "", text, flags=re.M)  # lines left empty
    return re.sub(r"\n{3,}", "\n\n", text)


def plain_marks(text: str) -> str:
    """The page shows answers as plain text, so Markdown marks would show as asterisks."""
    return ITALIC.sub(r"\1", STAR_BULLET.sub(r"\1- ", BOLD.sub("", text)))
# A request to explain again that asks for an example to be worked.
EXAMPLE = re.compile(r"\b(example|numerical|numeric|solve|solved|calculat\w*|worked|problem)s?\b", re.I)
# The "Follow-ups:" line that starts the last block of an answer (prompt rule 5),
# with any Markdown marks around it.
# Gemini sometimes words it "Follows:" (seen 2026-12-05) or "Follow-up questions:".
FOLLOW_UPS_LINE = re.compile(r"^[ \t#*]*follow(?:[- ]?ups?|s)(?:[ \t]+questions?)?[ \t*]*:[ \t*]*(.*)$",
                             re.I | re.M)
ITEM_MARK = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")
# Shown when the model writes no follow-ups. They ask about the answer above, so the
# chat explains it again from the same pages (AGAIN_RULE and POINTS_BACK match them).
DEFAULT_FOLLOW_UPS = ("Explain it more simply", "Give me an example of that",
                      "Explain it step by step")


def split_follow_ups(text: str) -> tuple[str, list[str]]:
    """(the answer without its "Follow-ups:" block, the suggested questions). Each
    question is checked: short, no links or tags, no passage numbers, no repeats."""
    found = list(FOLLOW_UPS_LINE.finditer(text))
    if not found:
        return text, []
    last = found[-1]
    lines = [last.group(1)] + text[last.end():].splitlines()
    questions, seen = [], set()
    for line in lines:
        line = citations.MARK.sub("", ITEM_MARK.sub("", line)).strip().strip('"').strip()
        if (not line or len(line) > config.CHAT_FOLLOW_UP_CHARS or "http" in line.lower()
                or "<" in line or ">" in line or line.lower() in seen):
            continue
        seen.add(line.lower())
        questions.append(line)
    return text[:last.start()].rstrip(), questions[: config.CHAT_FOLLOW_UPS]


# Words that point back at the answer above.
POINTS_BACK = re.compile(r"\b(it|its|this|that|these|those|them|above|your answer)\b", re.I)

AGENT_EMPTY = "The AI did not finish this answer. Try asking again."

REFUSAL_TEXT = (
    "I could not find this in your course material, so I will not guess. "
    "The closest pages are listed below in case they help."
)
OFF_TOPIC_TEXT = (
    "That is outside this course, or asks me to do graded work for you, so I will not "
    "answer it here. Ask me anything about the course and I will explain it."
)
PAGES_TEXT = (
    "AI answers are switched off for now, so here are the pages of your course "
    "material that best match the question."
)


@dataclass
class Prepared:
    question: str  # as the student typed it
    search_query: str  # standalone version used for searching
    passages: list[Passage]
    support: float | None
    supported: bool
    again: bool = False  # explaining the previous answer again, from its own pages
    previous_answer: str = ""
    # The messages before the previous answer (role, text), oldest first, for the answer.
    conversation: list[tuple[str, str]] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)  # tools used while answering (agentic Ask)


@dataclass
class Reply:
    kind: str  # ANSWER, GENERAL, REFUSAL, PAGES or ERROR
    text: str
    passages: list[Passage]  # cited passages for ANSWER, else the nearest pages of the material
    search_query: str = ""
    support: float | None = None
    check_pages: list[Passage] = field(default_factory=list)  # cited, read imperfectly
    again: bool = False  # the previous answer explained again, from the same pages
    follow_ups: list[str] = field(default_factory=list)  # suggested next questions
    steps: list[str] = field(default_factory=list)  # tools used, e.g. "Calculated: 1 - 0.96^10 = 0.335"


class Chat:
    def __init__(self, searcher, course_code: str, llm=None, mode: str = RERANKED,
                 threshold: float | None = None, facts: Passage | None = None,
                 agent: bool | None = None, topics: list[dict] = (), questions: list[dict] = ()):
        """facts: PrepPath's course facts (preppath/chat/facts.py), given with every question.
        agent: let the model call tools (default config.AGENT_ENABLED); topics and
        questions: the published rows, for the past_papers tool."""
        self.searcher = searcher
        self.course_code = course_code
        self.llm = llm
        self.mode = mode
        self.threshold = threshold
        self.facts = facts
        self.agent = config.AGENT_ENABLED if agent is None else agent
        self.topics, self.questions = list(topics), list(questions)

    def uses_tools(self) -> bool:
        return bool(self.agent) and self.llm is not None and hasattr(self.llm, "agent")

    def prepare(self, question: str, history: list[tuple[str, str]] = (),
                previous: list[Passage] = ()) -> Prepared:
        """history: the earlier messages (role, text), oldest first, without error
        replies. previous: the pages of the last answer (or general answer) in it.
        A follow-up gets them, and the previous answer, along with the new search; a
        request to explain that answer again gets only them, plus a search for a
        solved example when it asks for an example."""
        question = question.strip()[: config.MAX_QUESTION_CHARS]
        history = list(history)
        query, again = self.understand(question, history)
        answers = [i for i, (role, _) in enumerate(history) if role == "assistant"]
        last = answers[-1] if answers and previous else None
        last_answer = history[last][1] if last is not None else ""
        before = history[:last] + history[last + 1:] if last is not None else history
        conversation = [(role, text[: config.CHAT_HISTORY_CHARS])
                        for role, text in before[-config.CHAT_ANSWER_HISTORY_TURNS:]]
        if again and previous and last_answer:
            passages = list(previous)
            if EXAMPLE.search(question) or EXAMPLE.search(query):
                # A solved example from the course (tutorial, past paper) beats a made-up one.
                ids = {p.chunk_id for p in passages}
                found = self.searcher.search(query, self.course_code, self.mode, limit=config.CHAT_PASSAGES)
                passages += [p for p in found if p.chunk_id not in ids][: config.CHAT_EXAMPLE_PASSAGES]
            return Prepared(question, query, passages, None, True, again=True,
                            previous_answer=last_answer, conversation=conversation)
        found = self.searcher.search(query, self.course_code, self.mode, limit=config.CHAT_PASSAGES)
        ids = {p.chunk_id for p in found}
        earlier = [p for p in previous if p.chunk_id not in ids and p.path not in WRITTEN]
        passages = found + earlier[: config.CHAT_PREVIOUS_PASSAGES]
        if self.facts is not None:
            passages.append(self.facts)
        return Prepared(
            question, query, passages, support_score(found, self.mode),
            is_supported(found, self.mode, self.threshold), previous_answer=last_answer,
            conversation=conversation,
        )

    def rewrite(self, question: str, history: list[tuple[str, str]]) -> str:
        """A follow-up such as "and for confined ones?" becomes a full question."""
        return self.understand(question, history)[0]

    def understand(self, question: str, history: list[tuple[str, str]]) -> tuple[str, bool]:
        """(standalone question, whether it only asks to explain the previous answer again)."""
        history = history[-config.CHAT_HISTORY_TURNS:]
        if not any(role == "student" for role, _ in history):
            return question, False
        short = len(question.split()) <= config.FOLLOW_UP_MAX_WORDS
        if self.llm is not None:
            try:
                text = self.llm.complete(prompt.REWRITE_SYSTEM,
                                         prompt.rewrite_prompt(question, history)).strip()
                again = text.upper().startswith(prompt.AGAIN)
                if again:
                    text = text[len(prompt.AGAIN):].strip()
                # The model does not always mark it ("a numerical example of that"): a short
                # message asking for an example or a simpler version OF THAT counts too.
                again = again or (short and bool(AGAIN_RULE.search(question))
                                  and bool(POINTS_BACK.search(question)))
                if 0 < len(text) <= config.MAX_QUESTION_CHARS:
                    return text, again
            except LLMError:
                pass  # fall back to the rules below
        again = short and bool(AGAIN_RULE.search(question))
        if short and (again or FOLLOW_UP.search(question)):
            last = [text for role, text in history if role == "student"][-1]
            return f"{last} {question}", again
        return question, False

    def stream(self, prepared: Prepared, hint_level: int | None = None) -> Iterator[str]:
        """Raw answer text as it arrives. Call finish() on the joined text after."""
        if self.llm is None:
            return iter(())
        tools = self.uses_tools()
        system = prompt.system_prompt(self.course_code, hint_level, again=prepared.again, tools=tools)
        question = prompt.answer_prompt(prepared.search_query, prepared.passages, prepared.previous_answer,
                                        prepared.conversation)
        if tools:
            return self._with_tools(prepared, system, question)
        return self.llm.stream(system, question)

    def _with_tools(self, prepared: Prepared, system: str, question: str) -> Iterator[str]:
        """The agent loop (our own code): each turn the model answers (streamed) or asks
        for tools; we run them, give back the results and ask again. New passages are
        added to prepared.passages, numbered after the others, and steps to prepared.steps."""
        tools = Tools(self.searcher, self.course_code, self.mode, self.topics, self.questions,
                      given=prepared.passages)
        session = self.llm.agent(system, question, tools.declarations())
        written = False
        for turn in range(config.AGENT_MAX_STEPS + 1):
            final, shown = turn == config.AGENT_MAX_STEPS, False
            for piece in session.stream(final=final):
                shown = shown or bool(piece.strip())
                yield piece
            written = written or shown
            if final or not session.calls:  # tools are off on the last turn, whatever it asks
                if not written:  # not a refusal: the model wrote nothing at all
                    raise LLMError(AGENT_EMPTY)
                return
            if shown:  # text the model wrote before asking for tools
                yield "\n\n"
            results = []
            for number, call in enumerate(session.calls):
                if number >= config.AGENT_CALLS_PER_TURN:
                    results.append((call.name, {"error": "Too many tool calls at once: ask again for this one."}))
                    continue
                result = tools.run(call.name, call.args, len(prepared.passages) + 1)
                prepared.passages.extend(result.passages)
                if result.step:
                    prepared.steps.append(result.step)
                results.append((call.name, result.response))
            session.respond(results)

    def finish(self, prepared: Prepared, raw: str | None) -> Reply:
        base = dict(search_query=prepared.search_query, support=prepared.support, again=prepared.again,
                    steps=list(prepared.steps))
        # The nearest pages of the material, shown under a general answer or a refusal.
        nearest = [p for p in prepared.passages if p.path not in WRITTEN][: config.ANSWER_PASSAGES]
        if self.llm is None:
            return Reply(PAGES, PAGES_TEXT, nearest, **base)
        raw, follow_ups = split_follow_ups(without_tool_talk(plain_marks(raw or "")).strip())
        if raw.startswith(prompt.OFF_TOPIC):
            return Reply(REFUSAL, OFF_TOPIC_TEXT, [], **base)
        base["follow_ups"] = [q for q in follow_ups if q.lower() != prepared.question.lower()] \
            or list(DEFAULT_FOLLOW_UPS)
        general = raw.startswith(prompt.GENERAL)
        if general:
            raw = raw[len(prompt.GENERAL):].strip()
        checked = citations.check(raw, len(prepared.passages))
        if not raw or prompt.NOT_IN_MATERIAL in raw:
            return Reply(REFUSAL, REFUSAL_TEXT, nearest, **base)
        if general or not checked.cited:
            # Not from the material: shown with a label, never with the passages as its sources.
            text = re.sub(r"[ \t]+([.,;:])", r"\1", citations.MARK.sub("", raw)).strip()
            return Reply(GENERAL, text, nearest, **base)
        cited = [prepared.passages[n - 1] for n in checked.cited]
        # Renumber so the citations shown match the list of sources shown.
        text = citations.MARK.sub(
            lambda m: "".join(f"[{checked.cited.index(int(n)) + 1}]"
                              for n in m.group(1).split(",")),
            checked.text,
        )
        flagged = [p for p in cited if any(f in CHECK_PAGE_FLAGS for f in p.quality)]
        return Reply(ANSWER, text, cited, check_pages=flagged, **base)

    def reply(self, question: str, history=(), hint_level: int | None = None,
              previous: list[Passage] = ()) -> Reply:
        """The whole thing without streaming (evaluation and tests)."""
        prepared = self.prepare(question, history, previous)
        try:
            raw = "".join(self.stream(prepared, hint_level))
        except LLMError as error:
            return Reply(ERROR, str(error), prepared.passages, prepared.search_query,
                         prepared.support, steps=list(prepared.steps))
        return self.finish(prepared, raw)
