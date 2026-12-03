"""Practice (Phase 7): a topic's questions with the hint ladder, marking, mastery
updates and the prerequisite trace.

- Generated questions (made from the course pages, approved by the course
  owner) are marked by our own code: the chosen option, or a number within a
  small tolerance.
- Past-paper questions are self-marked after the paper's own answer is shown
  (got it / partly / not yet); without an answer in the material they do not
  change mastery.
- Hint ladder: hint, then next step, then the full solution.
- A failed answer starts the prerequisite trace: one quick question on each
  earlier topic it builds on, up to the earliest weak one, which the plan then
  puts first.

A mock paper (Phase 8) is the other choice on this page: app/mock_page.py.

All marking is our own code; no AI is used on this page.
"""

import streamlit as st

from app import study
from app.chat_page import SAFE_ID, plain
from preppath.practice import mastery as rules
from preppath.store import StoreError

EXAMS = {"midsem": "Midsem", "endsem": "Endsem", "quiz": "Quiz"}
SELF = {"Got it": "got it", "Partly": "partly", "Not yet": "not yet"}
TOPIC, MOCK = "A topic", "A mock paper"


def main(store) -> None:
    st.title("Practice")
    chosen = study.course_topics(store)
    if chosen is None:
        return
    code, topics = chosen
    names = {t["topic_id"]: t["name"] for t in topics}
    if st.radio("Practise", [TOPIC, MOCK], horizontal=True, key="practice_mode",
                label_visibility="collapsed") == MOCK:
        from app import mock_page  # imported here: it uses this page's helpers

        mock_page.main(store, code, names)
        return
    try:
        questions = store.questions(code)
        if trace(store, code, names, questions):
            return
        result_note(names)
        ids = list(names)
        if st.session_state.get("practice_topic") not in ids:
            st.session_state["practice_topic"] = ids[0]
        topic_id = st.selectbox("Topic", ids, format_func=lambda t: names[t], key="practice_topic")
        mastery = store.mastery(code).get(topic_id, 0.0)
        st.progress(mastery, text=f"Your mastery of this topic: {mastery:.0%}")
        mine = [q for q in questions if topic_id in q["topic_ids"]]
        mine.sort(key=lambda q: (q.get("source") != "generated", q["question_id"]))
        if not mine:
            st.info("No practice questions for this topic yet. Ask the chat about it instead.")
        for q in mine:
            with st.container(border=True):
                question(store, code, topic_id, q)
    except StoreError as error:
        st.error(str(error))


def question(store, code: str, topic_id: str, q: dict) -> None:
    qid = q["question_id"]
    generated = q.get("source") == "generated"
    if generated:
        st.caption("Practice question made from your course material by AI and checked by the course owner"
                   + (f" · {_pages(q)}" if q.get("sources") else ""))
    else:
        marks = f" · {q['marks']:g} mark{'' if q['marks'] == 1 else 's'}" if q.get("marks") else ""
        st.caption(f"Past paper: {EXAMS.get(q['exam_type'], q['exam_type'])} {plain(q['year'])}, "
                   f"question {plain(q['number'])}{marks} · {plain(q['file_name'])}, page {q['page']}")
    st.markdown(study.lines(q["text"]))
    done = st.session_state.get(f"done_{qid}")
    rung, answer_shown = ladder(q)

    if generated and q.get("options"):
        choice = st.radio("Your answer", q["options"], index=None, key=f"answer_{qid}", disabled=done is not None)
        if done is None and st.button("Check", key=f"check_{qid}", disabled=choice is None):
            score = rules.mark({"kind": "mcq", "correct": q["correct"]}, q["options"].index(choice))
            answered(store, code, topic_id, q, score, rung)
    elif generated:
        typed = st.text_input(f"Your answer ({plain(q.get('unit') or 'no unit')})", key=f"answer_{qid}",
                              disabled=done is not None)
        if done is None and st.button("Check", key=f"check_{qid}", disabled=not typed.strip()):
            try:
                value = float(typed.replace(",", "").strip())
            except ValueError:
                st.error("Type a number, such as 34.5 or 3.2e4.")
            else:
                answered(store, code, topic_id, q, rules.mark({"kind": "numerical", "answer": q["answer"]}, value),
                         rung)
    elif q.get("solution", "").strip():
        if answer_shown and done is None:
            mark = st.radio("How did you do, compared with the answer?", list(SELF), index=None,
                            horizontal=True, key=f"self_{qid}")
            if st.button("Save", key=f"check_{qid}", disabled=mark is None):
                answered(store, code, topic_id, q, rules.SELF_MARKS[SELF[mark]], rung, self_marked=True)
        elif done is None:
            st.caption("Work it out, then open the answer below and mark yourself.")
    else:
        st.caption("The material has no answer for this question, so it does not change your mastery. "
                   "Ask the chat about it if you are stuck.")

    done = st.session_state.get(f"done_{qid}")
    if done is not None:
        verdict = "Right" if done >= 1 else "Partly right" if done > 0 else "Not right this time"
        (st.success if done >= 1 else st.warning)(
            f"{verdict}. Your mastery of this topic is now {st.session_state.get(f'mastery_{qid}', 0):.0%}.")
        if generated and done < 1:
            st.markdown("**Answer:** " + plain(_answer(q)))


def ladder(q: dict) -> tuple[int, bool]:
    """The hint ladder: hint, next step, full solution (or the paper's answer).
    Returns how many rungs are open and whether the last one (the answer) is."""
    qid = q["question_id"]
    key = f"rung_{qid}"
    rungs = [("Hint", q.get("hint", "")), ("Next step", q.get("next_step", "")),
             ("Full solution" if q.get("source") == "generated" else "The paper's answer", q.get("solution", ""))]
    rungs = [(label, text) for label, text in rungs if text.strip()]
    open_rungs = st.session_state.get(key, 0)
    for label, text in rungs[:open_rungs]:
        st.markdown(f"**{label}:** {study.lines(text)}")
    if open_rungs < len(rungs):
        label = rungs[open_rungs][0]
        st.button(f"Show the {label.lower()}" if not label.startswith("The") else f"Show {label.lower()}",
                  key=f"ladder_{qid}", on_click=st.session_state.update, args=({key: open_rungs + 1},))
    return open_rungs, bool(rungs) and open_rungs >= len(rungs)


def answered(store, code: str, topic_id: str, q: dict, score: float, rung: int, self_marked: bool = False) -> None:
    qid = q["question_id"]
    new = study.record(store, code, topic_id, qid, "practice", score, self_marked, min(rung, 3))
    st.session_state[f"done_{qid}"] = score
    st.session_state[f"mastery_{qid}"] = new
    if rules.failed(score):
        st.session_state["trace"] = {"course": code, "topic": topic_id, "results": {}}
    st.rerun()


def trace(store, code: str, names: dict, questions: list[dict]) -> bool:
    """The prerequisite trace, if one is running. Returns True while it takes the page."""
    state = st.session_state.get("trace")
    if not state or state["course"] != code:
        return False
    topics = {t: [] for t in names}
    try:
        for row in store.topics():
            if row["course_code"] == code:
                topics[row["topic_id"]] = list(row["prerequisite_ids"])
    except StoreError as error:
        st.error(str(error))
        return True
    results = state["results"]
    while True:
        next_topic, weakest = rules.trace(state["topic"], topics, results)
        if next_topic is None:
            break
        if study.quick_question(questions, next_topic) is None:
            results[next_topic] = True  # nothing to test it with: assume it is fine
            continue
        break
    if weakest is not None:
        st.session_state.pop("trace")
        if weakest == state["topic"] and not results:
            return False  # the topic has no prerequisites: nothing to trace
        planned = store.study_settings(code) is not None
        if planned:
            store.save_study_settings(code, focus_topic=weakest)
        st.session_state["trace_result"] = (weakest, planned)
        back_to(state["topic"])
        st.rerun()
    q = study.quick_question(questions, next_topic)
    st.subheader("Let's find where the gap starts")
    st.write(f"You missed a question on **{plain(names[state['topic']])}**. It builds on "
             f"**{plain(names[next_topic])}**: one quick question on that.")
    with st.container(border=True):
        st.markdown(study.lines(q["text"]))
        choice = st.radio("Your answer", q["options"], index=None, key=f"trace_{q['question_id']}")
        if st.button("Check", key=f"trace_check_{q['question_id']}", disabled=choice is None):
            score = rules.mark({"kind": "mcq", "correct": q["correct"]}, q["options"].index(choice))
            study.record(store, code, next_topic, q["question_id"], "trace", score)
            results[next_topic] = not rules.failed(score)
            st.rerun()
    if st.button("Stop checking and go back to practice"):
        st.session_state.pop("trace")
        back_to(state["topic"])
        st.rerun()
    return True


def back_to(topic_id: str) -> None:
    """Open the practice page on this topic again: Streamlit forgets the topic choice
    while the trace hides it."""
    st.session_state["practice_topic"] = topic_id


def result_note(names: dict) -> None:
    weakest, planned = st.session_state.pop("trace_result", (None, False))
    if weakest not in names:
        return
    if planned:
        st.success(f"The gap starts at **{plain(names[weakest])}**. "
                   "Your plan now puts it first, right after anything it builds on.")
    else:
        st.success(f"The gap starts at **{plain(names[weakest])}**. Set your exam date on Today's plan "
                   "to get a plan; practise this topic first.")


def _answer(q: dict) -> str:
    if q.get("options"):
        return q["options"][q["correct"]]
    return f"{q['answer']:.4g} {q.get('unit') or ''}".strip()


def _pages(q: dict) -> str:
    parts = []
    for s in q.get("sources") or []:
        label = f"{s.get('file_name', '')}, page {s.get('page', '')}"
        if SAFE_ID.fullmatch(s.get("drive_id") or ""):
            label = f"[{plain(label)}](https://drive.google.com/file/d/{s['drive_id']}/view)"
        else:
            label = plain(label)
        parts.append(label)
    return "; ".join(parts)

