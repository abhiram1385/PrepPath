"""The doubt chat screen: ask about your course, get an answer that cites pages.

Course text and answers are shown as plain text, never as Markdown or HTML, so
nothing inside a document can add links or formatting to the page.

With a `store` (Phase 4, logged-in students) each question first counts
against the daily cap in the database, every reply has a report button, and
errors are logged without the question text.

With `course_data` (the published topics and past-paper questions) every question
also gets PrepPath's course facts, so "which topic comes most in exams?" is
answered from the reviewed topic list (preppath/chat/facts.py).
"""

import os
import re
import time
from dataclasses import dataclass

import streamlit as st

from preppath import config
from preppath.chat import history as chat_history
from preppath.chat.chat import (ANSWER, ERROR, GENERAL, PAGES, REFUSAL, Chat, Reply,
                                split_follow_ups, without_tool_talk)
from preppath.chat.facts import course_facts
from preppath.chat.llm import CountedLLM, LLMError
from preppath.chat.prompt import HINT_LABELS
from preppath.chat.search import RERANKED
from preppath.chat.starters import starters

MARKDOWN_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+!|<>~$])")
SAFE_ID = re.compile(r"[A-Za-z0-9_-]+")
FULL_SOLUTION = max(HINT_LABELS)


@dataclass
class Engine:
    searcher: object
    llm: object | None
    courses: set  # course codes that have chunks in the index


GENERAL_NOTE = ("Not from your course material: a general answer by the AI. "
                "Check it against your notes or ask your instructor.")


def main(store=None, course_data=None, history=None) -> None:
    """history: where the student's chats are saved (the database, or the laptop's file)."""
    st.title("PrepPath")
    st.caption(
        "Ask a doubt about your course. Answers come from your course material first "
        "and cite the file and page; anything not from it is labelled."
    )
    try:
        engine = load_engine()
    except Exception as error:  # Qdrant, model files or settings
        if store is not None:
            store.log_error("search_open", type(error).__name__)
            st.error("The course search is not available right now. Try again in a few minutes.")
        else:
            st.error(
                f"Could not open the search index: {error}. If the indexing command "
                "is running, wait for it to finish, then reload this page."
            )
        return
    # Courses in the index, plus (on the laptop) courses set up but not indexed yet.
    codes = sorted(engine.courses | set(course_codes()))
    if not codes:
        st.info("No course material is available yet. See docs/ingestion.md.")
        return
    if st.session_state.get("ask_course") not in codes:  # a saved chat of a course not offered here
        st.session_state.pop("ask_course", None)
    code = st.selectbox("Course", codes, key="ask_course")
    notice = st.session_state.pop("chat_notice", None)
    if notice:
        st.warning(notice)
    if code not in engine.courses:
        st.info(f"{code} has no search index yet. Run: python -m scripts.index run --course {code}")
        return
    if engine.llm is None:
        st.info(
            "AI answers are switched off until the course material may be sent to "
            "the AI service, so you get the best-matching pages instead."
        )
    hint_mode = st.toggle(
        "Hint mode",
        help="For problems: get a hint first, then the next step, then the full solution.",
    )

    messages = st.session_state.setdefault("messages", {}).setdefault(code, [])
    for index, message in enumerate(messages):
        show(message, last=index == len(messages) - 1, store=store, code=code, number=index)

    usage = st.session_state.get("usage")
    if usage is not None:
        st.caption(f"{usage.used} of {usage.cap} questions used today.")
    pending = st.session_state.pop("pending", None)  # set by a hint, suggestion or starter button
    welcome = st.empty()  # a new, empty chat: what to ask, cleared once a question is asked
    if not messages and not pending:
        with welcome.container():
            show_starters(starters(code, topics_for(course_data, code)), hint_mode)
    hint = input_hint(messages)
    question = st.chat_input(hint, max_chars=config.MAX_QUESTION_CHARS)
    if hint.startswith(TRY):
        st.html(TAB_ACCEPTS, unsafe_allow_javascript=True)  # Tab fills the box with the suggestion
    if question and question.strip():
        pending = (question.strip(), 1 if hint_mode else None)
    if pending:
        welcome.empty()
    if pending and allowed(store):
        ask(engine, code, messages, *pending, store=store, facts=facts_for(course_data, code, store),
            rows=course_rows(course_data, code, store))
        save_chat(history, code, messages, store)
        st.rerun()


STARTER_ICONS = (":material/flag:", ":material/lightbulb:", ":material/history_edu:", ":material/calculate:")
# Our own fixed style for the starter buttons only (inside the "starters" container).
STARTER_CARDS = """<style>
.st-key-starters button { height: 100%; min-height: 4.25rem; justify-content: flex-start;
  text-align: left; padding: 0.6rem 0.9rem; }
.st-key-starters button > div, .st-key-starters button > div > span { justify-content: flex-start; }
.st-key-starters button * { white-space: normal !important; overflow: visible !important;
  text-overflow: clip !important; text-align: left; }
.st-key-starters [data-testid="stColumn"] > div,
.st-key-starters [data-testid="stColumn"] [data-testid="stElementContainer"],
.st-key-starters [data-testid="stColumn"] .stButton { height: 100%; }
</style>"""


def show_starters(questions: list[str], hint_mode: bool) -> None:
    """The welcome of a new chat and its conversation starters (preppath/chat/starters.py).
    A starter is asked like a typed question, so it counts toward the daily limit."""
    st.subheader(":orange[:material/lightbulb:] What's your doubt?", anchor=False)
    st.markdown("Ask anything about this course. Answers come from your lecture notes, with "
                "the file and page. Or start with one of these:")
    # Two per row, as cards whose text wraps (owner, 2026-12-06): Streamlit's buttons keep
    # their label on one line and cut long topic names off with "…", so STARTER_CARDS lets
    # these few wrap, left-aligned, the two in a row the same height.
    st.html(STARTER_CARDS)
    with st.container(key="starters"):
        for row in range(0, len(questions), 2):
            for column, number in zip(st.columns(2), range(row, min(row + 2, len(questions)))):
                text = questions[number]
                column.button(
                    plain(text), key=f"starter_{number}", width="stretch",
                    icon=STARTER_ICONS[number % len(STARTER_ICONS)],
                    on_click=st.session_state.update,
                    kwargs={"pending": (text, 1 if hint_mode else None)})


def topics_for(course_data, code: str) -> list[dict]:
    """The published topics for the starters, read once per course in this session; a
    failure gives the general starters."""
    if course_data is None:
        return []
    kept = st.session_state.setdefault("starter_topics", {})
    if code not in kept:
        try:
            kept[code] = [t for t in course_data.topics() or [] if t.get("course_code") == code]
        except Exception:
            return []
    return kept[code]


# ---------------------------------------------------------------- saved chats

def save_chat(history, code: str, messages: list, store=None) -> None:
    """Saves the course's open chat after each answer. A failure never stops the chat."""
    if history is None or not messages:
        return
    ids = st.session_state.setdefault("chat_ids", {})
    try:
        ids[code] = history.save_conversation(ids.get(code), code, chat_history.title(messages),
                                              chat_history.to_saved(messages))
    except Exception as error:  # the database, or no saved-chats table yet
        if store is not None:
            store.log_error("chat_save", type(error).__name__)
        st.session_state["chat_notice"] = ("This chat could not be saved, so it will not be in "
                                           "your chats after you log out.")
    st.session_state.pop("chat_list", None)  # the list is read again, newest first


def history_sidebar(history) -> None:
    """The student's saved chats in the side panel, newest first: open one, start a new
    one, or delete one (its ⋮ menu)."""
    if history is None:
        return
    st.markdown("**Chats**")
    st.button("New chat", key="new_chat", icon=":material/edit_square:", on_click=new_chat)
    if "chat_list" not in st.session_state:
        try:
            st.session_state["chat_list"] = history.conversations(config.CHAT_LIST_ROWS)
        except Exception:  # the database, or no saved-chats table yet
            st.caption("Saved chats are not available right now.")
            return
    chats = st.session_state["chat_list"]
    if not chats:
        st.caption("Your chats will appear here.")
    code = st.session_state.get("ask_course")
    current = st.session_state.get("chat_ids", {}).get(code) if code else None
    for chat in chats:
        number = chat["id"]
        left, right = st.columns([7, 1], vertical_alignment="center", gap="small")
        left.button(f"{plain(chat['course_code'])} · {plain(chat['title'])}", key=f"chat_{number}",
                    type="secondary" if number == current else "tertiary", width="stretch",
                    on_click=open_chat, args=(history, number))
        with right.popover("", icon=":material/more_vert:", type="tertiary"):
            st.caption("Delete this chat? It cannot be undone.")
            st.button("Delete", key=f"delete_chat_{number}", on_click=delete_chat,
                      args=(history, number))


def open_chat(history, number: int) -> None:
    """Shows a saved chat on Ask, with its course."""
    try:
        row = history.conversation(number)
    except Exception:
        row = None
    if row is None:
        st.session_state["chat_notice"] = "That chat could not be opened. Try again in a minute."
        st.session_state.pop("chat_list", None)
    else:
        code = row["course_code"]
        st.session_state.setdefault("messages", {})[code] = chat_history.from_saved(row["messages"])
        st.session_state.setdefault("chat_ids", {})[code] = number
        st.session_state["ask_course"] = code
    st.session_state["page"] = ask_page()


def ask_page() -> str:
    from app.study import ASK  # app.study imports this module

    return ASK


def new_chat() -> None:
    """An empty chat on Ask for the course chosen there; the old one stays saved."""
    code = st.session_state.get("ask_course")
    if code:
        st.session_state.setdefault("messages", {})[code] = []
        st.session_state.setdefault("chat_ids", {}).pop(code, None)
    st.session_state["page"] = ask_page()


def delete_chat(history, number: int) -> None:
    try:
        history.delete_conversation(number)
    except Exception:
        st.session_state["chat_notice"] = "That chat could not be deleted. Try again in a minute."
        return
    ids = st.session_state.setdefault("chat_ids", {})
    for code, open_number in list(ids.items()):
        if open_number == number:  # it was open: Ask starts a new chat
            st.session_state.setdefault("messages", {})[code] = []
            del ids[code]
    st.session_state.pop("chat_list", None)


def facts_for(course_data, code: str, store=None):
    """The course facts passage, built once per course in this session; None without
    published topics. A failure only leaves the facts out."""
    if course_data is None:
        return None
    kept = st.session_state.setdefault("course_facts", {})
    if code not in kept:
        try:
            kept[code] = course_facts(code, course_data.topics(), course_data.questions(code))
        except Exception as error:  # the database or the published files
            if store is not None:
                store.log_error("course_facts", type(error).__name__)
            return None
    return kept[code]


def course_rows(course_data, code: str, store=None) -> tuple[list, list]:
    """(published topics, past-paper questions) for the agent's past_papers tool, read
    once per course in this session, and only when the agent is on. A failure only
    leaves the tool out."""
    if course_data is None or not config.AGENT_ENABLED:
        return [], []
    kept = st.session_state.setdefault("course_rows", {})
    if code not in kept:
        try:
            kept[code] = (list(course_data.topics() or []), list(course_data.questions(code) or []))
        except Exception as error:  # the database or the published files
            if store is not None:
                store.log_error("course_rows", type(error).__name__)
            return [], []
    return kept[code]


def allowed(store) -> bool:
    """Counts the question against today's cap. The database decides."""
    if store is None:
        return True
    from preppath.store import StoreError

    try:
        usage = store.use_message()
    except StoreError as error:
        st.error(str(error))
        return False
    st.session_state["usage"] = usage
    if not usage.allowed:
        st.warning(f"You have used all {usage.cap} questions for today. The limit "
                   "resets at midnight (India time).")
    return usage.allowed


def llm_on() -> bool:
    """Whether AI answers are on, without loading the models."""
    return bool(config.LLM_ALLOWED and os.environ.get("GEMINI_API_KEY", "").strip())


def course_codes() -> list[str]:
    if not config.COURSES_FILE.is_file():
        return []
    from preppath.ingest.courses import load_courses

    return sorted(load_courses(config.COURSES_FILE))


@st.cache_resource(show_spinner="Loading the search models…")
def load_engine() -> Engine:
    """Opened once per server process and shared by every student: it holds
    only the search models and the index connection, no student data.

    Qdrant Cloud when QDRANT_URL is set (the deployed app), else the local
    index on the laptop, which allows one process at a time.
    """
    from preppath.chat.llm import load_llm
    from preppath.chat.search import Reranker, Searcher
    from preppath.index import vector_index
    from preppath.index.embed import FastEmbedder

    config.load_env()
    if os.environ.get("QDRANT_URL", "").strip():
        settings = config.require_settings("search")
        client = vector_index.open_cloud(settings["QDRANT_URL"], settings["QDRANT_API_KEY"])
    else:
        client = vector_index.open_local()
    name = vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL)
    courses = vector_index.course_codes(client, name)
    searcher = Searcher(client, name, FastEmbedder(), Reranker())
    return Engine(searcher, load_llm(), courses)


class CachedSearch:
    """Identical searches in the same course reuse results for a day. Search
    results are course passages, the same for every student."""

    def __init__(self, searcher):
        self.searcher = searcher

    def search(self, question, course_code, mode=RERANKED, limit=config.ANSWER_PASSAGES):
        return _cached_search(self.searcher, question, course_code, mode, limit)


@st.cache_data(ttl=config.SEARCH_CACHE_SECONDS, max_entries=config.SEARCH_CACHE_ENTRIES,
               show_spinner=False)
def _cached_search(_searcher, question, course_code, mode, limit):
    return _searcher.search(question, course_code, mode, limit=limit)


def ask(engine: Engine, code: str, messages: list, question: str, level: int | None,
        store=None, facts=None, rows=((), ())) -> None:
    """rows: the published topics and past-paper questions, for the agent's tools."""
    llm = CountedLLM(engine.llm) if engine.llm is not None else None
    chat = Chat(CachedSearch(engine.searcher), code, llm, facts=facts, topics=rows[0], questions=rows[1])
    # Error replies ("the AI service is busy") are left out, so the thread goes on
    # from the last real answer.
    kept = [m for m in messages if not (m["role"] == "assistant" and m["reply"].kind == ERROR)]
    history = [(m["role"], m["text"]) for m in kept]
    answers = [m["reply"] for m in kept if m["role"] == "assistant"]
    last = answers[-1] if answers else None
    # The last answer's pages, for follow-ups; not for the hint steps, which
    # ask the same question again on purpose.
    previous = last.passages if last is not None and last.kind in (ANSWER, GENERAL) and not level else []
    messages.append({"role": "student", "text": question, "label": HINT_LABELS.get(level)})
    with st.chat_message("user"):
        st.markdown(plain(question))
    with st.chat_message("assistant"):
        started = time.perf_counter()
        try:
            with st.spinner("Searching your course material…"):
                prepared = chat.prepare(question, history, previous)
        except Exception as error:  # Qdrant Cloud or the models failed
            if store is not None:
                store.log_error("search", type(error).__name__)
            messages.append({"role": "assistant", "text": SEARCH_FAILED, "question": question,
                             "level": level, "reply": Reply(ERROR, SEARCH_FAILED, [])})
            return
        searched = time.perf_counter()
        box, raw = st.empty(), ""
        if chat.uses_tools():
            box.caption(WORKING)  # replaced by the answer as it arrives
        try:
            for piece in chat.stream(prepared, level):
                raw += piece
                box.markdown(plain(split_follow_ups(without_tool_talk(raw))[0]) + " ▌")  # suggestions: buttons
            reply = chat.finish(prepared, raw)
        except LLMError as error:
            reply = Reply(ERROR, str(error), prepared.passages, prepared.search_query,
                          prepared.support, steps=list(prepared.steps))
            if store is not None:
                store.log_error("llm", str(error))
        box.empty()
        if store is not None:
            store.record_answer(round((searched - started) * 1000), round((time.perf_counter() - searched) * 1000),
                                llm.calls if llm else 0)
    messages.append({"role": "assistant", "text": reply.text, "reply": reply,
                     "question": question, "level": level})


SEARCH_FAILED = "Searching the course material failed. Try again in a minute."
WORKING = "Working it out: searching, calculating or looking up past papers…"


def steps_line(reply) -> str:
    """The tools used for an answer, one line (agentic Ask); empty if none."""
    steps = getattr(reply, "steps", None) or []  # replies kept from before Phase 10 lack it
    return "Steps: " + " · ".join(plain(step) for step in steps) if steps else ""


def show(message: dict, last: bool, store=None, code: str = "", number: int = 0) -> None:
    if message["role"] == "student":
        with st.chat_message("user"):
            if message.get("label"):
                st.caption(message["label"])
            st.markdown(plain(message["text"]))
        return
    reply: Reply = message["reply"]
    with st.chat_message("assistant"):
        if reply.kind == ERROR:
            st.error(reply.text)
            return
        if reply.kind == PAGES:
            st.info(reply.text)
        else:
            if reply.kind == GENERAL:
                st.warning(GENERAL_NOTE)
            st.markdown(keep_lines(plain(reply.text)))
        if steps_line(reply):
            st.caption(steps_line(reply))
        if reply.kind == ANSWER and getattr(reply, "again", False):  # replies kept from before an update lack it
            st.caption("Explained again from the same pages as the answer above.")
        if reply.kind == ANSWER:
            st.markdown("**Sources**")
        elif reply.passages:
            st.markdown({REFUSAL: "**Closest pages**", GENERAL: "**Closest pages in your material**"}
                        .get(reply.kind, "**Matching pages**"))
        for source, passage in enumerate(reply.passages, start=1):  # not `number`: that names the message
            st.markdown(f"\\[{source}\\] {source_line(passage)}")
            if reply.kind == PAGES:
                st.text(excerpt(passage.text))
        if reply.check_pages:
            pages = "; ".join(plain(p.source) for p in reply.check_pages)
            st.warning(
                f"Check the original page: {pages}. It was read by text recognition "
                "or has little text, so equations and diagrams may be wrong or missing."
            )
        elif reply.kind == ANSWER:
            st.caption("Equations and diagrams are not always captured as text: "
                       "open the page to see them.")
        level = message.get("level")
        if last and reply.kind in (ANSWER, GENERAL) and level and level < FULL_SOLUTION:
            following = level + 1
            st.button(
                HINT_LABELS[following],
                on_click=st.session_state.update,
                kwargs={"pending": (message["question"], following)},
            )
        follow_ups = suggestions(message) if last else []
        if follow_ups:
            st.caption("Ask next:")
            for i, text in enumerate(follow_ups):
                st.button(plain(text), key=f"follow_up_{number}_{i}",
                          on_click=st.session_state.update, kwargs={"pending": (text, None)})
        if store is not None:
            report_button(store, code, message, number)


def suggestions(message: dict | None) -> list[str]:
    """The suggested next questions of an answer; none for refusals, errors, the
    page list or hint steps (those have their own button)."""
    if not message or message["role"] != "assistant" or message.get("level"):
        return []
    reply: Reply = message["reply"]
    if reply.kind not in (ANSWER, GENERAL):
        return []
    return list(getattr(reply, "follow_ups", None) or [])  # replies kept from before an update lack it


def input_hint(messages: list) -> str:
    """The grey text in the empty question box: the top suggestion after an answer."""
    follow_ups = suggestions(messages[-1] if messages else None)
    return f"{TRY}{follow_ups[0]}" if follow_ups else ASK_HINT


ASK_HINT = "Ask a doubt about this course"
TRY = "Try: "

# Tab in the empty question box fills it with the suggested question shown in grey, ready
# to send with Enter. Our own fixed script: it reads the suggestion from the box's grey
# text when Tab is pressed, so no answer or model text is ever placed inside the script.
# The text is set as the box's value (plain text), never as HTML.
TAB_ACCEPTS = """<script>
(() => {
  if (window.preppathTabAccepts) return;
  window.preppathTabAccepts = true;
  document.addEventListener("keydown", (event) => {
    const box = event.target;
    if (event.key !== "Tab" || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey
        || !(box instanceof HTMLTextAreaElement) || box.value !== ""
        || !box.closest('[data-testid="stChatInput"]')
        || !(box.placeholder || "").startsWith("%s")) return;
    event.preventDefault();
    const text = box.placeholder.slice(%d);
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(box, text);
    box.dispatchEvent(new Event("input", {bubbles: true}));
    box.setSelectionRange(text.length, text.length);
  }, true);
})();
</script>""" % (TRY, len(TRY))


def report_button(store, code: str, message: dict, number: int) -> None:
    """Lets the student flag a wrong or unhelpful reply for the owner to read."""
    if message.get("reported"):
        st.caption("Reported. Thank you.")
        return
    with st.popover("Report a problem"):
        with st.form(f"report_{number}"):
            note = st.text_area("What is wrong? (optional)",
                                max_chars=config.REPORT_NOTE_MAX_CHARS)
            sent = st.form_submit_button("Send report")
        st.caption("The report holds this question, the reply and its sources.")
    if not sent:
        return
    from preppath.store import StoreError

    reply: Reply = message["reply"]
    sources = "; ".join(p.source for p in reply.passages)
    try:
        store.save_report(code, message.get("question", ""), f"[{reply.kind}] {reply.text}",
                          sources, note)
    except StoreError as error:
        st.error(str(error))
        return
    message["reported"] = True
    st.rerun()


def source_line(passage) -> str:
    line = plain(passage.source)
    if SAFE_ID.fullmatch(passage.drive_id or ""):
        line += f" · [open in Drive]({passage.link})"
    return line


def excerpt(text: str, limit: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


LIST_ITEM = re.compile(r"^\s*(-|\d+[.)])\s")


def keep_lines(text: str) -> str:
    """Markdown joins lines that are not separated by a blank line, and runs a line
    after a list into the last item. Keep the model's lines: a blank line between any
    two lines, except between items of one list."""
    out = []
    for line in text.split("\n"):
        if out and out[-1].strip() and line.strip() and not (LIST_ITEM.match(out[-1]) and LIST_ITEM.match(line)):
            out.append("")
        out.append(line)
    return "\n".join(out)


def plain(text: str) -> str:
    """Escape Markdown, so text is shown exactly as written."""
    return MARKDOWN_SPECIAL.sub(r"\\\1", text)
