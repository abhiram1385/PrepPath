"""The Learn screen (Phases 5 and 6): a course's reviewed topics and lessons.

Shows each topic's place in the study order, its prerequisites, how much of past
exams it takes (PYQ weight, with the papers and marks behind it) and how well the
course material covers it, plus its approved lesson (Phase 6) and its reviewed
past-paper questions.

`source` (topics, questions) and `lesson_source` (lessons) are the student's store
(Supabase, read-only tables) or, in laptop mode, the copies of the rows last
published from the laptop. With a `study` store (Phase 7) the student can mark a
lesson as studied, which the plan then counts, and the topic opened from
Today's plan is shown open. Text from the course data is
shown as plain text, never as Markdown.
"""

import streamlit as st

from app import lesson_view
from app.chat_page import plain
from preppath.store import StoreError

STUDY_ORDER, PYQ_WEIGHT = "Study order", "PYQ weight"
COVERAGE = {
    "covered": ("Covered", "Covered in the course material."),
    "partial": ("Partly covered", "Only partly covered in the course material, so the chat "
                "may answer thinly. Check your notes or the textbook."),
    "missing": ("Not covered", "Not in the course material, so the chat cannot answer "
                "questions on it."),
}
EXAMS = {"midsem": "Midsem", "endsem": "Endsem", "quiz": "Quiz"}


def main(source, lesson_source, study=None) -> None:
    st.title("Learn")
    st.caption("The course's topics in study order: what each needs first, how much past "
               "exams ask about it and how well the course material covers it.")
    try:
        rows = source.topics()
    except StoreError as error:
        st.error(str(error))
        return
    if not rows:
        st.info("No topics are published for any course yet.")
        return
    codes = sorted({r["course_code"] for r in rows})
    code = st.selectbox("Course", codes, key="topics_course")
    topics = [r for r in rows if r["course_code"] == code]
    try:
        questions = source.questions(code)
        lessons = {r["topic_id"]: r for r in lesson_source.lessons(code) if r["version"] == "detailed"}
        reads = study.lessons_read(code) if study else None
    except StoreError as error:
        st.error(str(error))
        return

    weight_note(topics[0]["pyq_papers_total"])
    counts = {status: sum(t["coverage"] == status for t in topics) for status in COVERAGE}
    st.caption(" · ".join(f"{COVERAGE[s][0]}: {n}" for s, n in counts.items()) +
               f" · {len(lessons)} lessons · {len(questions)} past-paper questions")
    order = st.radio("Order by", (STUDY_ORDER, PYQ_WEIGHT), horizontal=True, key="topics_order")
    if order == PYQ_WEIGHT:
        topics = sorted(topics, key=lambda t: (-t["pyq_weight"], t["study_order"]))
    names = {t["topic_id"]: t["name"] for t in topics}
    table(topics)
    st.subheader("Details")
    for topic in topics:
        details(topic, names, lessons.get(topic["topic_id"]),
                [q for q in questions if topic["topic_id"] in q["topic_ids"] and q.get("source", "pyq") == "pyq"],
                (study, code, reads) if study else None)


def weight_note(papers: int) -> None:
    if papers == 0:
        st.info("No past-paper questions are reviewed yet, so every topic shows the same "
                "PYQ weight for now.")
    elif papers < 6:
        st.info(f"PYQ weights come from only {papers} past paper{'s' if papers > 1 else ''}, "
                "so they are blended toward an equal share. Treat them as a rough guide; "
                "the marks and paper counts show what each rests on.")
    else:
        st.caption(f"PYQ weights come from {papers} past papers.")


def table(topics: list[dict]) -> None:
    top = max((t["pyq_weight"] for t in topics), default=0) * 100 or 1
    st.dataframe(
        [{
            "#": t["study_order"],
            "Topic": t["name"],
            "Unit": t["unit"],
            "PYQ weight": round(t["pyq_weight"] * 100, 1),
            "Past marks": t["pyq_marks"],
            "Papers": t["pyq_papers"],
            "Coverage": COVERAGE[t["coverage"]][0],
        } for t in topics],
        hide_index=True,
        width="stretch",
        column_config={
            "#": st.column_config.NumberColumn(help="Study order: 1 first", width="small"),
            "PYQ weight": st.column_config.ProgressColumn(
                format="%.1f%%", min_value=0, max_value=top,
                help="Share of past-exam marks, blended toward equal when there are few papers"),
            "Past marks": st.column_config.NumberColumn(format="%g"),
        },
    )


def details(topic: dict, names: dict, lesson: dict | None, questions: list[dict],
            studied: tuple | None = None) -> None:
    label = f"{topic['study_order']}. {plain(topic['name'])}"
    with st.expander(label, expanded=topic["topic_id"] == st.session_state.get("learn_topic")):
        if topic["description"]:
            st.markdown(plain(topic["description"]))
        needs = [plain(names.get(p, p)) for p in topic["prerequisite_ids"]]
        st.markdown("**Study first:** " + (", ".join(needs) if needs else "nothing"))
        st.markdown(f"**PYQ weight:** {topic['pyq_weight']:.1%} "
                    f"({topic['pyq_marks']:g} marks in {topic['pyq_questions']} questions "
                    f"from {topic['pyq_papers']} of {topic['pyq_papers_total']} papers; "
                    f"raw share {topic['pyq_raw_share']:.1%})")
        heading, explanation = COVERAGE[topic["coverage"]]
        st.markdown(f"**Coverage:** {heading}. {explanation}")
        st.caption(plain(topic["coverage_detail"]))
        if lesson:
            st.divider()
            st.markdown("#### Lesson")
            st.caption("Written by AI from the course material and approved by the course "
                       "owner. Each point cites its source page: check it there.")
            lesson_view.show(lesson["content"], lesson["passages"], key=topic["topic_id"])
            if studied:
                mark_studied(topic["topic_id"], *studied)
            st.divider()
        if questions:
            st.markdown(f"**Past-paper questions ({len(questions)})**")
        for q in questions:
            question(q, topic["topic_id"])


def mark_studied(topic_id: str, store, code: str, reads: set[str]) -> None:
    if topic_id in reads:
        st.caption("You marked this lesson as studied: your plan now gives this topic practice only.")
    elif st.button("I've studied this lesson", key=f"read_{topic_id}"):
        try:
            store.mark_lesson_read(code, topic_id)
        except StoreError as error:
            st.error(str(error))
            return
        st.rerun()


def question(q: dict, topic_id: str) -> None:
    if q.get("marks"):
        marks = f"{q['marks']:g} mark{'' if q['marks'] == 1 else 's'}"
    else:
        marks = "marks not given"
    st.caption(f"{EXAMS.get(q['exam_type'], q['exam_type'])} {plain(q['year'])}, "
               f"question {plain(q['number'])} · {marks} · {q['type']} · "
               f"{plain(q['file_name'])}, page {q['page']}")
    st.markdown(lines(q["text"]))
    if q.get("solution") and st.toggle("Show the solution", key=f"solution_{topic_id}_{q['question_id']}"):
        st.markdown(lines(q["solution"]))


def lines(text: str) -> str:
    """Plain text that keeps its line breaks (answer options, solution steps):
    Markdown would otherwise join single lines into one paragraph."""
    return "  \n".join(plain(line) for line in text.strip().splitlines())
