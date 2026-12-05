"""What the study screens share (Phase 7): page names, today's date in India,
the course choice, the topics for the planner, and recording an answer.

`store` is the signed-in student's store (Supabase) or, in laptop mode, the
laptop store. Course data comes from it read-only; study data is the student's own.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import streamlit as st

from app.chat_page import plain
from preppath import config
from preppath.practice import mastery as rules
from preppath.practice.planner import PlanTopic
from preppath.store import StoreError

PLAN, LEARN, PRACTICE, ASK = "Today's plan", "Learn", "Practice", "Ask"
PAGES = (PLAN, LEARN, PRACTICE, ASK)
ADMIN = "Admin"  # Phase 9: only for admin accounts
# How the side panel shows each page (2026-12-06, owner's choice "Option A"): a small icon
# for every page, and Ask, the main feature, as a bold "Ask a doubt" with a bulb and a
# caption. The page values above stay the same.
PAGE_LABELS = {
    PLAN: ":material/today: Today's plan",
    LEARN: ":material/menu_book: Learn",
    PRACTICE: ":material/edit_note: Practice",
    ASK: ":orange[:material/lightbulb:] **Ask a doubt**",
    ADMIN: ":material/admin_panel_settings: Admin",
}
PAGE_CAPTIONS = {ASK: "Answers from your notes"}


def today() -> date:
    return datetime.now(ZoneInfo(config.DAY_TIMEZONE)).date()


def go(page: str, **state) -> None:
    """A button callback: open another page (and set its choices, such as the topic)."""
    st.session_state["page"] = page
    st.session_state.update(state)


def course_topics(store) -> tuple[str, list[dict]] | None:
    """The course the student picks and its topics in study order, or None after
    showing why there is nothing to study."""
    try:
        rows = store.topics()
    except StoreError as error:
        st.error(str(error))
        return None
    if not rows:
        st.info("No topics are published for any course yet.")
        return None
    codes = sorted({r["course_code"] for r in rows})
    code = st.selectbox("Course", codes, key="course")
    return code, sorted((r for r in rows if r["course_code"] == code), key=lambda r: r["study_order"])


def plan_topics(topics: list[dict]) -> list[PlanTopic]:
    return [PlanTopic(t["topic_id"], t["name"], t["pyq_weight"], list(t["prerequisite_ids"]), t["study_order"])
            for t in topics]


def quick_question(questions: list[dict], topic_id: str) -> dict | None:
    """The topic's first quick multiple-choice question (used by the diagnostic and the trace)."""
    found = [q for q in questions if q.get("quick") and q.get("options") and topic_id in q["topic_ids"]]
    return min(found, key=lambda q: q["question_id"]) if found else None


def record(store, course: str, topic_id: str, question_id: str, kind: str, score: float,
           self_marked: bool = False, hints_used: int = 0) -> float:
    """Save an answer and update the topic's mastery. Returns the new mastery."""
    old = store.mastery(course).get(topic_id, 0.0)
    new = rules.updated(old, score)
    store.save_attempt(course, topic_id, question_id, kind, score, self_marked, hints_used)
    store.save_mastery(course, {topic_id: new})
    return new


def lines(text: str) -> str:
    """Plain text that keeps its line breaks."""
    return "  \n".join(plain(line) for line in (text or "").strip().splitlines())
