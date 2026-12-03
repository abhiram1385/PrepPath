"""One doubt, from question to cited answer or refusal (our own code).

    rewrite follow-up -> search -> refuse if support is weak -> answer with LLM
    -> check citations -> refuse if nothing valid is cited

A follow-up that only asks to explain the previous answer again ("more simply",
"give an example") skips the search: the model gets the previous answer and the
pages it cited, and the citations are checked as usual. New facts always go
through the search and the refusal check.

Without an LLM (not allowed yet, or no key) the reply lists the best-matching
pages instead of an answer, so the chat still helps and nothing is sent away.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from preppath import config
from preppath.chat import citations, prompt
from preppath.chat.llm import LLMError
from preppath.chat.search import RERANKED, Passage, is_supported, support_score

ANSWER, REFUSAL, PAGES, ERROR = "answer", "refusal", "pages", "error"
# Pages read by OCR or with little text may have equations or diagrams wrong.
CHECK_PAGE_FLAGS = ("ocr", "garbled", "little_text", "empty")
FOLLOW_UP = re.compile(r"^(and|also|what about|how about|why|so)\b|\b(it|its|this|that|these|those|they|them)\b", re.I)
# Without the model's rewrite: a short message asking to explain the previous answer again.
AGAIN_RULE = re.compile(
    r"\b(simpl(er|y|e words)|easier|example|elaborate|clarify|rephrase|step by step|in other words"
    r"|explain (it|this|that) (again|more)|what do you mean|(don'?t|did ?n'?t|do not) (understand|get))\b",
    re.I,
)
# Words that point back at the answer above.
POINTS_BACK = re.compile(r"\b(it|its|this|that|these|those|them|above|your answer)\b", re.I)

REFUSAL_TEXT = (
    "I could not find this in your course material, so I will not guess. "
    "The closest pages are listed below in case they help."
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


@dataclass
class Reply:
    kind: str  # ANSWER, REFUSAL, PAGES or ERROR
    text: str
    passages: list[Passage]  # cited passages for ANSWER, else the nearest ones
    search_query: str = ""
    support: float | None = None
    check_pages: list[Passage] = field(default_factory=list)  # cited, read imperfectly
    again: bool = False  # the previous answer explained again, from the same pages


class Chat:
    def __init__(self, searcher, course_code: str, llm=None, mode: str = RERANKED,
                 threshold: float | None = None):
        self.searcher = searcher
        self.course_code = course_code
        self.llm = llm
        self.mode = mode
        self.threshold = threshold

    def prepare(self, question: str, history: list[tuple[str, str]] = (),
                previous: list[Passage] = ()) -> Prepared:
        """previous: the pages cited by the last answer, if the last reply was an answer.
        A request to explain that answer again is answered from those pages, with no
        new search: they already passed the refusal check and the citation check."""
        question = question.strip()[: config.MAX_QUESTION_CHARS]
        history = list(history)
        query, again = self.understand(question, history)
        last_answer = history[-1][1] if history and history[-1][0] == "assistant" else ""
        if again and previous and last_answer:
            return Prepared(question, query, list(previous), None, True,
                            again=True, previous_answer=last_answer)
        passages = self.searcher.search(query, self.course_code, self.mode)
        return Prepared(
            question, query, passages, support_score(passages, self.mode),
            is_supported(passages, self.mode, self.threshold),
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
        if self.llm is None or not prepared.supported:
            return iter(())
        return self.llm.stream(
            prompt.system_prompt(self.course_code, hint_level, again=prepared.again),
            prompt.answer_prompt(prepared.search_query, prepared.passages, prepared.previous_answer),
        )

    def finish(self, prepared: Prepared, raw: str | None) -> Reply:
        base = dict(search_query=prepared.search_query, support=prepared.support, again=prepared.again)
        if not prepared.supported:
            return Reply(REFUSAL, REFUSAL_TEXT, prepared.passages, **base)
        if self.llm is None:
            return Reply(PAGES, PAGES_TEXT, prepared.passages, **base)
        checked = citations.check(raw or "", len(prepared.passages))
        if checked.refused:
            return Reply(REFUSAL, REFUSAL_TEXT, prepared.passages, **base)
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
                         prepared.support)
        return self.finish(prepared, raw)
