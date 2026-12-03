"""Today's plan (Phase 7): setup, the 10-minute diagnostic, today's tasks,
progress and readiness.

The plan is made by our own code (preppath/practice/planner.py) from the
student's mastery, exam date and daily hours every time the page opens, so it
follows every practice answer. No AI is used on this page.
"""

from datetime import date, timedelta

import streamlit as st

from app import study
from app.chat_page import plain
from preppath.practice import mastery as rules
from preppath.practice.planner import LEARN, make_plan
from preppath.store import StoreError

NOT_STUDIED = "Not studied yet"


def main(store) -> None:
    st.title("Today's plan")
    chosen = study.course_topics(store)
    if chosen is None:
        return
    code, topics = chosen
    try:
        settings = store.study_settings(code)
        if settings is None or st.session_state.get("edit_settings"):
            setup(store, code, settings)
        elif not settings["diagnostic_done"]:
            diagnostic(store, code, topics)
        else:
            today(store, code, topics, settings)
    except StoreError as error:
        st.error(str(error))


def setup(store, code: str, settings: dict | None) -> None:
    st.write("Tell PrepPath when your exam is and how long you can study each day. "
             "Your plan is made from this, the past-paper weight of each topic and how well you know it.")
    tomorrow = study.today() + timedelta(days=1)
    with st.form("setup"):
        exam = st.date_input("Exam date", value=max(_date(settings, "exam_date") or tomorrow, tomorrow),
                             min_value=tomorrow)
        hours = st.number_input("Hours you can study per day", min_value=0.5, max_value=16.0, step=0.5,
                                value=float(settings["daily_hours"]) if settings else 2.0)
        if st.form_submit_button("Save"):
            store.save_study_settings(code, exam_date=exam, daily_hours=hours)
            st.session_state["edit_settings"] = False
            st.rerun()


def diagnostic(store, code: str, topics: list[dict]) -> None:
    questions = store.questions(code)
    asked = [(t, study.quick_question(questions, t["topic_id"])) for t in topics]
    asked = [(t, q) for t, q in asked if q]
    st.subheader("Diagnostic: about 10 minutes")
    st.write(f"One quick question on each of {len(asked)} topics, to see where you stand. "
             f"Choose **{NOT_STUDIED}** for topics you have not studied: that is fine and helps the plan. "
             "The questions are made from your course material and checked by the course owner.")
    with st.form("diagnostic"):
        for n, (topic, q) in enumerate(asked, start=1):
            st.markdown(f"**{n}. {plain(topic['name'])}**  \n{study.lines(q['text'])}")
            st.radio("Your answer", [*q["options"], NOT_STUDIED], index=None, key=f"diag_{q['question_id']}",
                     label_visibility="collapsed")
        done = st.form_submit_button("Finish the diagnostic")
    skip = st.button("Skip it: start every topic at 0")
    if not (done or skip):
        return
    results = {t["topic_id"]: None for t in topics}  # topics without a question start at 0
    if done:
        for topic, q in asked:
            choice = st.session_state.get(f"diag_{q['question_id']}")
            if choice is None or choice == NOT_STUDIED:
                score = None
            else:
                score = rules.mark({"kind": "mcq", "correct": q["correct"]}, q["options"].index(choice))
            results[topic["topic_id"]] = score
            store.save_attempt(code, topic["topic_id"], q["question_id"], "diagnostic", score or 0.0)
    store.save_mastery(code, rules.diagnostic(results))
    store.save_study_settings(code, diagnostic_done=True)
    st.rerun()


def today(store, code: str, topics: list[dict], settings: dict) -> None:
    names = {t["topic_id"]: t["name"] for t in topics}
    weights = {t["topic_id"]: t["pyq_weight"] for t in topics}
    known = store.mastery(code)
    reads = store.lessons_read(code)
    focus = settings.get("focus_topic") or None
    exam = _date(settings, "exam_date")
    now = study.today()
    with_lesson = {lesson["topic_id"] for lesson in store.lessons(code)}
    with_questions = {t for q in store.questions(code) for t in q["topic_ids"]}
    # a topic without a lesson gets practice time only; one with neither is left out
    planned = [t for t in topics if t["topic_id"] in with_lesson | with_questions]
    skipped = [t["name"] for t in topics if t not in planned]
    no_learning = reads | {t["topic_id"] for t in planned if t["topic_id"] not in with_lesson}
    usual = float(settings["daily_hours"])
    hours_today = settings.get("today_hours") if _date(settings, "today_date") == now else None
    plan = make_plan(study.plan_topics(planned), known, now, exam, usual, no_learning,
                     first=focus if focus in names else None,
                     day_hours={now: float(hours_today)} if hours_today is not None else None)

    left, middle, right = st.columns(3)
    left.metric("Readiness", f"{rules.readiness(known, weights):.0%}",
                help="Your mastery averaged over the topics, weighted by how much past exams ask about each")
    middle.metric("Days to the exam", max((exam - now).days, 0))
    right.metric("Practice answers", sum(a["kind"] == "practice" for a in store.attempts(code)))
    if focus in names:
        st.info(f"Your practice showed a gap in **{plain(names[focus])}**, which later topics build on, "
                "so the plan puts it first, right after anything it builds on.")
    if plan.note:
        st.warning(plan.note)
    if plan.dropped:
        st.warning("Not enough time for: " + ", ".join(plain(n) for n in plan.dropped) +
                   ". Study more hours a day or move the exam date to fit them in.")

    if skipped:
        st.caption("Not in the plan, as there is no lesson or practice for it yet: "
                   + ", ".join(plain(n) for n in skipped) + ". Ask the chat about it.")

    st.subheader("Today")
    hours_today_form(store, code, usual, hours_today)
    first = plan.days[0] if plan.days and plan.days[0].day == now else None
    if first is None and plan.days:
        st.write("A day off: nothing planned for today." if hours_today == 0 else "Nothing planned for today.")
    for n, task in enumerate(first.tasks if first else []):
        task_row(task, f"task_{n}", code)
    later = [d for d in plan.days if d.day != now]
    if later:
        with st.expander("Want to do more today?"):
            st.caption(f"Next in your plan ({later[0].day:%a %d %b}). Your plan follows what you learn: "
                       "a lesson marked as studied or practice answers change the coming days.")
            for n, task in enumerate(later[0].tasks):
                task_row(task, f"more_{n}", code)
    if later:
        with st.expander(f"Coming days ({len(later)})"):
            for day in later:
                st.markdown(f"**{day.day:%a %d %b}:** " + "; ".join(
                    f"{'learn' if t.kind == LEARN else 'practise'} {plain(t.name)} ({t.minutes} min)"
                    for t in day.tasks))

    st.subheader("Progress")
    st.dataframe(
        [{"#": t["study_order"], "Topic": t["name"], "Mastery": round(known.get(t["topic_id"], 0.0) * 100),
          "Lesson studied": "yes" if t["topic_id"] in reads else ""} for t in topics],
        hide_index=True, width="stretch",
        column_config={"Mastery": st.column_config.ProgressColumn(format="%d%%", min_value=0, max_value=100)})
    with st.expander("Change the exam date or hours, or take the diagnostic again"):
        st.button("Change the exam date or hours", on_click=st.session_state.update,
                  args=({"edit_settings": True},))
        if st.button("Take the diagnostic again"):
            store.save_study_settings(code, diagnostic_done=False, focus_topic="")
            st.rerun()


def hours_today_form(store, code: str, usual: float, hours_today: float | None) -> None:
    """Change the hours of today only (0 for a day off); other days keep the usual hours."""
    if hours_today is not None:
        st.caption(f"Today: {hours_today:g} hours, changed for today only (usually {usual:g}).")
    with st.expander("Different hours today?"):
        with st.form("hours_today", border=False):
            hours = st.number_input("Hours you can study today", min_value=0.0, max_value=16.0, step=0.5,
                                    value=float(hours_today if hours_today is not None else usual),
                                    help="0 for a day off. Only today changes; the plan moves the rest on.")
            if st.form_submit_button("Save for today"):
                store.save_study_settings(code, today_date=study.today(), today_hours=hours)
                st.rerun()
        if hours_today is not None and st.button(f"Back to my usual {usual:g} hours"):
            store.save_study_settings(code, today_date=None, today_hours=None)
            st.rerun()


def task_row(task, key: str, code: str) -> None:
    cols = st.columns([4, 1])
    if task.kind == LEARN:
        cols[0].markdown(f"**Learn:** {plain(task.name)} · {task.minutes} min")
        cols[1].button("Open lesson", key=key, on_click=study.go,
                       args=(study.LEARN,), kwargs={"learn_topic": task.topic_id, "topics_course": code})
    else:
        cols[0].markdown(f"**Practise:** {plain(task.name)} · {task.minutes} min")
        cols[1].button("Practise", key=key, on_click=study.go,
                       args=(study.PRACTICE,), kwargs={"practice_topic": task.topic_id})


def _date(settings: dict | None, name: str) -> date | None:
    value = (settings or {}).get(name)
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])
