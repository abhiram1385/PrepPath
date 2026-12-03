"""Mock papers (Phase 8), inside the Practice page.

A student picks a published mock paper (made from the course material by AI,
following the real papers' marks, question types and time, checked by our code
and an independent solve, and approved by the course owner), starts it and
writes it against the clock. The database records the start time, so leaving
or refreshing the page does not stop the clock; a paper in parts (Part I, then
Part II) runs each part with its own time. Answers are saved as the student
goes. When time is up or the student hands it in, written (theory) answers are
self-marked against the model answer, then our code marks the paper and shows
the results per section and topic, and each topic's score updates mastery once,
so readiness and Today's plan follow.

All marking and timing is our own code; no AI is used on this page.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from app import study
from app.chat_page import plain
from app.practice_page import SELF, _pages
from preppath import config
from preppath.mock import marking
from preppath.mock.blueprint import NUMERICAL, OPTIONS, THEORY, TRUEFALSE
from preppath.store import StoreError

KIND_NAMES = {TRUEFALSE: "TRUE/FALSE", OPTIONS: "Objective", NUMERICAL: "Numerical", THEORY: "Written answer"}


def now() -> datetime:
    return datetime.now(timezone.utc)


def when(text: str) -> datetime:
    value = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def main(store, code: str, names: dict[str, str]) -> None:
    try:
        papers = {p["paper_id"]: p for p in store.mock_papers(code)}
        if not papers:
            st.info("No mock paper for this course yet.")
            return
        attempts = [a for a in store.mock_attempts(code) if a["paper_id"] in papers]
        open_attempt = next((a for a in reversed(attempts) if not a.get("submitted_at")), None)
        shown = st.session_state.get("mock_results")
        if open_attempt is not None:
            write(store, code, papers[open_attempt["paper_id"]], open_attempt, names)
        elif shown is not None and any(a["id"] == shown for a in attempts):
            attempt = next(a for a in attempts if a["id"] == shown)
            results(papers[attempt["paper_id"]], attempt, names)
        else:
            choose(store, code, papers, attempts)
    except StoreError as error:
        st.error(str(error))


# ------------------------------------------------------------------ choosing

def choose(store, code: str, papers: dict[str, dict], attempts: list[dict]) -> None:
    st.caption("Mock papers are made from your course material by AI, following the past papers' marks, "
               "question types and time. Our code checked every question and a second, independent AI "
               "solved it; the course owner approved each one.")
    for paper in papers.values():
        with st.container(border=True):
            st.markdown(f"**{plain(paper['title'])}** · {paper['marks']:g} marks · {_duration(paper['minutes'])}")
            for s in paper["sections"]:
                if len(paper["sections"]) > 1:
                    st.caption(f"{plain(s['name'])}: {s['marks']:g} marks, {_duration(s['minutes'])}"
                               + (", then the next part starts" if s is not paper["sections"][-1] else ""))
            rules = []
            if any(s.get("negative") for s in paper["sections"]):
                rules.append("TRUE/FALSE has negative marking: a wrong answer loses the marks a right one "
                             "gets; no answer gets 0")
            if any(s.get("multiple") for s in paper["sections"]):
                rules.append("objective questions may have more than one correct option: tick all of them")
            rules.append("numerical answers count within 2% of the right value")
            st.caption("Rules: " + "; ".join(rules) + ".")
            st.caption("Follows: " + plain("; ".join(paper.get("based_on") or [])))
            if paper.get("warning"):
                st.warning(paper["warning"])
            done = [a for a in attempts if a["paper_id"] == paper["paper_id"] and a.get("submitted_at")]
            for a in done:
                st.button(f"See results of {when(a['started_at']).astimezone(ZoneInfo(config.DAY_TIMEZONE)):%d %b, %H:%M}: "
                          f"{a['score']:g} of {a['max_score']:g}", key=f"see_{a['id']}",
                          on_click=st.session_state.update, args=({"mock_results": a["id"]},))
            sure = st.checkbox(f"I have {_duration(paper['minutes'])} now: the clock starts when I start and "
                               "keeps running if I leave the page.", key=f"sure_{paper['paper_id']}")
            if st.button("Start the paper", key=f"start_{paper['paper_id']}", disabled=not sure, type="primary"):
                store.start_mock(code, paper["paper_id"])
                st.rerun()


# ------------------------------------------------------------------ writing

def write(store, code: str, paper: dict, attempt: dict, names: dict[str, str]) -> None:
    sections = paper["sections"]
    times = marking.schedule(when(attempt["started_at"]), [s["minutes"] for s in sections],
                             [when(t) for t in attempt.get("ended_early") or []])
    moment = now()
    index = marking.current_section(times, moment)
    saved = dict(attempt.get("answers") or {})
    st.subheader(plain(paper["title"]))
    if index is None:
        finish(store, code, paper, attempt, saved, names)
        return
    section = sections[index]
    countdown(times[index][1], section["name"] if len(sections) > 1 else "the paper")
    if len(sections) > 1:
        st.markdown(f"**{plain(section['name'])}** ({section['marks']:g} marks) · part {index + 1} of {len(sections)}")
    if section.get("negative"):
        st.caption("TRUE/FALSE in this part has negative marking: leave it blank if you are unsure.")
    mine = [q for q in paper["questions"] if q["section"] == section["name"]]
    answers = {}
    for n, q in enumerate(mine, start=1):
        with st.container(border=True):
            answers[q["question_id"]] = answer_widget(attempt["id"], n, q, saved.get(q["question_id"]))
    merged = {k: v for k, v in {**saved, **answers}.items() if v is not None}  # a cleared answer is removed
    if merged != saved and marking.accepts(times, index, now()):
        store.save_mock(attempt["id"], answers=merged)
        st.caption("Answers saved.")
    last = index == len(sections) - 1
    label = "Hand in the paper" if last else f"Finish {section['name']} and start {sections[index + 1]['name']}"
    sure = st.checkbox("I have finished this part" if not last else "I want to hand in the paper now",
                       key=f"end_{attempt['id']}_{index}")
    if st.button(label, disabled=not sure, key=f"end_button_{attempt['id']}_{index}"):
        ended = list(attempt.get("ended_early") or [])
        ended += [t[1].isoformat() for t in times[len(ended):index]]  # parts that ran to their limit
        store.save_mock(attempt["id"], ended_early=[*ended, now().isoformat()])
        st.rerun()


def countdown(end: datetime, name: str) -> None:
    @st.fragment(run_every=config.MOCK_TIMER_SECONDS)
    def clock():
        left = (end - now()).total_seconds()
        if left <= 0:
            st.rerun()  # the part is over: show the next part or mark the paper
        minutes, seconds = divmod(int(left), 60)
        st.info(f"Time left for {plain(name)}: **{minutes // 60}:{minutes % 60:02d}:{seconds:02d}** "
                f"(ends at {end.astimezone(ZoneInfo(config.DAY_TIMEZONE)):%H:%M}). "
                "Your answers are saved as you go.")
    clock()


def answer_widget(attempt_id: int, n: int, q: dict, saved):
    """Shows one question and returns the student's current answer (None if none)."""
    key = f"mock_{attempt_id}_{q['question_id']}"
    st.markdown(f"**{n}.** {KIND_NAMES.get(q['kind'], q['kind'])} · {q['marks']:g} mark{'s' if q['marks'] != 1 else ''}"
                + (" · negative marking" if q.get("negative") else ""))
    st.markdown(study.lines(q["text"]))
    if q["kind"] == TRUEFALSE:
        if key not in st.session_state and saved is not None:
            st.session_state[key] = q["options"][saved]
        choice = st.radio("Your answer", q["options"], index=None, horizontal=True, key=key)
        return q["options"].index(choice) if choice is not None else None
    if q["kind"] == OPTIONS and q.get("multiple"):
        st.caption("Tick every correct option.")
        ticked = []
        for i, option in enumerate(q["options"]):
            box = f"{key}_{i}"
            if box not in st.session_state:
                st.session_state[box] = i in (saved or [])
            if st.checkbox(plain(option), key=box):
                ticked.append(i)
        return ticked or None
    if q["kind"] == OPTIONS:
        if key not in st.session_state and saved:
            st.session_state[key] = q["options"][saved[0]]
        choice = st.radio("Your answer", q["options"], index=None, key=key)
        return [q["options"].index(choice)] if choice is not None else None
    if q["kind"] == NUMERICAL:
        values = []
        for i, part in enumerate(q["parts"], start=1):
            box = f"{key}_{i}"
            if box not in st.session_state and saved and i <= len(saved) and saved[i - 1] is not None:
                st.session_state[box] = f"{saved[i - 1]:g}"
            label = (f"Part {i} ({part['marks']:g} marks): " + plain(part["text"])) if len(q["parts"]) > 1 \
                else plain(part["text"]) or "Your answer"
            unit = part.get("unit")
            typed = st.text_input(f"{label} — " + (f"answer in {plain(unit)}" if unit else "a number without a unit"),
                                  key=box)
            try:
                values.append(float(typed.replace(",", "").strip()) if typed.strip() else None)
            except ValueError:
                st.error("Type a number, such as 34.5 or 3.2e4.")
                values.append(None)
        return values if any(v is not None for v in values) else None
    st.text_area("Your answer (stays on this page; you mark it yourself after the paper)", key=key)
    return None  # theory: self-marked after the paper


# ------------------------------------------------------------------ marking

def finish(store, code: str, paper: dict, attempt: dict, saved: dict, names: dict[str, str]) -> None:
    """The paper is over: self-mark the written answers, then mark it and update mastery."""
    written = [q for q in paper["questions"] if q["kind"] == THEORY]
    st.success("Time is up or you handed the paper in. Your saved answers are marked now.")
    marks = {}
    if written:
        st.markdown("**Mark your written answers** against the model answer: "
                    "all the points (got it), some (partly) or few (not yet).")
        for q in written:
            with st.container(border=True):
                st.markdown(study.lines(q["text"]))
                mine = st.session_state.get(f"mock_{attempt['id']}_{q['question_id']}", "")
                if mine.strip():
                    st.markdown("**Your answer:** " + study.lines(mine))
                st.markdown("**Model answer:** " + study.lines(q.get("model_answer") or ""))
                st.markdown("**Examiners look for:**  \n" + "  \n".join("· " + plain(p) for p in q.get("marking_points") or []))
                choice = st.radio("How did you do?", list(SELF), index=None, horizontal=True,
                                  key=f"self_mock_{attempt['id']}_{q['question_id']}")
                marks[q["question_id"]] = SELF[choice] if choice else None
    if st.button("See my results", type="primary", disabled=any(v is None for v in marks.values()),
                 key=f"mark_{attempt['id']}"):
        answers = {**saved, **marks}
        result = marking.mark_paper(paper["questions"], answers)
        store.save_mock(attempt["id"], answers=answers, marks=result.marks, score=round(result.total.got, 2),
                        max_score=result.total.possible, submitted_at=now())
        old = store.mastery(code)
        store.save_mastery(code, marking.new_mastery(old, result))
        st.session_state["mock_results"] = attempt["id"]
        st.session_state["mock_old_mastery"] = {t: old.get(t, 0.0) for t in result.topics}
        st.rerun()


# ------------------------------------------------------------------ results

def results(paper: dict, attempt: dict, names: dict[str, str]) -> None:
    questions = paper["questions"]
    answers = attempt.get("answers") or {}
    result = marking.mark_paper(questions, answers)
    st.subheader(f"{plain(paper['title'])}: {result.total.got:g} of {result.total.possible:g} marks")
    if paper.get("warning"):
        st.caption(paper["warning"])
    if len(result.sections) > 1:
        st.markdown("  \n".join(f"**{plain(name)}:** {s.got:g} of {s.possible:g}" for name, s in result.sections.items()))
    if result.negative:
        st.caption(f"Negative marking took away {result.negative:g} marks.")
    if result.self_marked:
        st.caption(f"{result.self_marked} written answer{'s were' if result.self_marked != 1 else ' was'} "
                   "marked by you.")
    old = st.session_state.get("mock_old_mastery") or {}
    rows = []
    for topic_id, score in sorted(result.topics.items(), key=lambda kv: kv[1].got / kv[1].possible):
        row = {"Topic": names.get(topic_id, topic_id), "Marks": f"{score.got:g} of {score.possible:g}",
               "Score": f"{max(0.0, score.got) / score.possible:.0%}"}
        if topic_id in old:
            row["Mastery before"] = f"{old[topic_id]:.0%}"
        rows.append(row)
    st.markdown("**By topic** (weakest first)")
    st.table(rows)
    st.info("Each topic's score has updated your mastery, so your readiness and Today's plan now follow "
            "these results.")
    st.button("Open Today's plan", on_click=study.go, args=(study.PLAN,))
    st.markdown("**Questions, answers and solutions**")
    for n, q in enumerate(questions, start=1):
        with st.expander(f"{n}. {q['section'] if len(paper['sections']) > 1 else ''} "
                         f"{KIND_NAMES.get(q['kind'], q['kind'])}: {result.marks[q['question_id']]:g} of {q['marks']:g}"):
            st.markdown(study.lines(q["text"]))
            st.markdown("**Your answer:** " + plain(_given(q, answers.get(q["question_id"]))))
            st.markdown("**Right answer:** " + plain(_right(q)))
            st.markdown("**Solution:** " + study.lines(q.get("solution") or ""))
            if q.get("sources"):
                st.caption("From " + _pages(q))
    if st.button("Back to the mock papers"):
        st.session_state.pop("mock_results", None)
        st.session_state.pop("mock_old_mastery", None)
        st.rerun()


def _given(q: dict, answer) -> str:
    if answer is None or answer == []:
        return "not answered"
    if q["kind"] == TRUEFALSE:
        return q["options"][answer]
    if q["kind"] == OPTIONS:
        return "; ".join(q["options"][i] for i in answer)
    if q["kind"] == NUMERICAL:
        return "; ".join("–" if v is None else f"{v:g}" for v in answer)
    return f"self-marked: {answer}"


def _right(q: dict) -> str:
    if q["kind"] in (TRUEFALSE, OPTIONS):
        return "; ".join(q["options"][i] for i in q["correct"])
    if q["kind"] == NUMERICAL:
        return "; ".join(f"{p['answer']:.6g} {p.get('unit') or ''}".strip() for p in q["parts"])
    return q.get("model_answer") or ""


def _duration(minutes: int) -> str:
    hours, rest = divmod(int(minutes), 60)
    if not hours:
        return f"{rest} min"
    return f"{hours} h" + (f" {rest} min" if rest else "")
