"""A page for reviewing mock papers (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/mock_app.py

Two steps:

- **Scope** (after `python -m scripts.mock blueprint`): which exam's mock covers
  each topic. The draft follows the past papers; change any topic, then accept.
  Accepting rebuilds the blueprints (sections, time, marks and which topic each
  question slot gets) with your scope. Papers already written keep theirs.
- **Questions** (after `python -m scripts.mock generate`): one section at a time,
  each question with its answer, our calculator's result for every numerical
  part, the independent solver's answer, the notes and the passages beside it.
  Decide each one: approve, reject or redo with a note (the next generate run
  writes it again with your note). A paper is published only when every question
  is approved.

Saving writes the files under data/mock/<course>/ at once. Nothing is uploaded
by this page.
"""

import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app import lesson_view  # noqa: E402
from app.chat_page import plain  # noqa: E402
from app.study import lines  # noqa: E402
from preppath import config  # noqa: E402
from preppath.ingest.pipeline import CourseFiles  # noqa: E402
from preppath.mock import blueprint as plan  # noqa: E402
from preppath.mock import publish  # noqa: E402
from preppath.mock import questions as mock  # noqa: E402
from preppath.index.chunk_store import ChunkStore  # noqa: E402
from preppath.practice import calc  # noqa: E402
from preppath.topics import graph  # noqa: E402

SCOPE, QUESTIONS = "Scope", "Questions"
STATUSES = {mock.UNREVIEWED: "Not reviewed yet", mock.APPROVED: "Approve",
            mock.REJECTED: "Reject", mock.REDO: "Redo (the next run writes it again, with your note)"}
KIND_NAMES = {plan.TRUEFALSE: "TRUE/FALSE", plan.OPTIONS: "objective", plan.NUMERICAL: "numerical",
              plan.THEORY: "theory (self-marked)"}


@st.cache_data(show_spinner=False)
def passage_texts(course: str, database: str) -> dict[str, str]:
    """Chunk ID -> text, from the local index (the files keep only the chunk IDs)."""
    if not Path(database).is_file():
        return {}
    with ChunkStore(database) as store:
        return {c.chunk_id: c.text for c in store.chunks(course)}


def course_graph(course: str):
    path = config.TOPICS_DIR / f"{course}.json"
    return graph.load(path) if path.exists() else None


def topic_order(topic_graph) -> tuple[list[str], dict[str, str]]:
    names = {t.topic_id: t.name for t in topic_graph.topics}
    try:
        return graph.study_order(topic_graph), names
    except graph.GraphError:  # a prerequisite loop: keep the file order
        return list(names), names


def cited(numbers: list[int], passages: dict[int, dict]) -> str:
    found = [passages[n] for n in numbers if n in passages]
    if not found:
        return "Cites no passage."
    return "Cites: " + "; ".join(rf"\[{p['number']}\] " + plain(f"{p['file_name']}, page {p['page']}")
                                 for p in found)


def main() -> None:
    st.set_page_config(page_title="PrepPath mock papers", layout="wide")
    st.title("Review the mock papers")
    folder = config.MOCK_DIR
    courses = sorted(p.name for p in folder.iterdir() if (p / "blueprint.json").exists()) \
        if folder.exists() else []
    if not courses:
        st.info("No blueprint yet. Run: python -m scripts.mock blueprint --course <code>")
        return
    course = st.selectbox("Course", courses)
    message_kind, text = st.session_state.pop("message", (None, None))
    if message_kind:
        getattr(st, message_kind)(text)
    step = st.radio("Step", [SCOPE, QUESTIONS], horizontal=True, key="step")
    topic_graph = course_graph(course)
    if topic_graph is None:
        st.error(f"No topic graph for {course}.")
        return
    if step == SCOPE:
        scope_step(course, topic_graph)
    else:
        questions_step(course, topic_graph)


def scope_step(course: str, topic_graph) -> None:
    path = plan.setup_file(course)
    setup = plan.load_setup(path)
    order, names = topic_order(topic_graph)
    st.caption("Accepted by you." if setup.reviewed else "A draft from the past papers: not accepted yet.")
    choices = [*config.MOCK_EXAMS, plan.NOT_IN_MOCK]
    labels = {plan.NOT_IN_MOCK: "not in a mock", **{e: e for e in config.MOCK_EXAMS}}
    with st.form("scope"):
        st.markdown("**Which exam covers each topic**")
        chosen = {}
        for topic_id in order:
            marks = {e: sum(q.marks / len(q.topic_ids) for q in setup.questions
                            if q.exam_type == e and topic_id in q.topic_ids) for e in config.MOCK_EXAMS}
            seen = ", ".join(f"{e} {m:g} marks" for e, m in marks.items() if m) or "in no past paper"
            current = setup.scope.get(topic_id, plan.NOT_IN_MOCK)
            chosen[topic_id] = st.selectbox(
                f"{names[topic_id]} ({seen}" + ("" if topic_id in setup.available else "; no material") + ")",
                choices, index=choices.index(current) if current in choices else len(choices) - 1,
                format_func=labels.get, key=f"scope-{topic_id}")
        if st.form_submit_button("Accept the scope and rebuild the blueprints"):
            rebuilt = replace(setup.rebuilt(topic_graph, chosen), reviewed=True)
            plan.save_setup(rebuilt, path)
            st.session_state["message"] = ("success", "Scope accepted; blueprints rebuilt. Papers already "
                                                      "written keep their own blueprint.")
            st.rerun()
    for exam, blueprint in setup.blueprints.items():
        with st.container(border=True):
            st.markdown(f"**Mock {exam}**: {blueprint.marks:g} marks, {blueprint.minutes} min, "
                        f"{len(blueprint.slots)} questions; rests on {'; '.join(blueprint.papers) or 'no paper'}")
            for section in blueprint.sections:
                st.caption(f"{section.name}: {section.marks:g} marks, {section.minutes} min, follows "
                           f"{section.template}" + (", negative marking on TRUE/FALSE" if section.negative else ""))
            if blueprint.warning:
                st.warning(blueprint.warning)
            for note in blueprint.notes:
                st.info(note)
            given: dict[str, float] = {}
            for slot in blueprint.slots:
                given[slot.topic_id] = given.get(slot.topic_id, 0) + slot.marks
            st.table([{"Topic": names.get(t, t), "Target marks": f"{target:g}",
                       "Slots' marks": f"{given.get(t, 0):g}"} for t, target in blueprint.topic_marks.items()])


def questions_step(course: str, topic_graph) -> None:
    folder = config.MOCK_DIR / course
    paths = sorted(folder.glob(f"{course}-*.json"))
    if not paths:
        st.info(f"No mock paper yet. Run: python -m scripts.mock generate --course {course} --exam midsem")
        return
    papers = {mock.load(p).paper_id: p for p in paths}
    paper_id = st.selectbox("Paper", list(papers))
    path = papers[paper_id]
    paper = mock.load(path)
    _, names = topic_order(topic_graph)
    statuses = [q["status"] for q in paper.questions]
    approved = statuses.count(mock.APPROVED)
    st.progress(approved / len(statuses) if statuses else 0.0,
                text=f"{approved} of {len(statuses)} approved · {statuses.count(mock.REJECTED)} rejected · "
                     f"{statuses.count(mock.REDO)} to redo · {statuses.count(mock.UNREVIEWED)} not reviewed")
    problems = publish.ready(paper)
    st.caption(f"{paper.title} · {paper.model} · written {paper.generated} · "
               + ("ready to publish" if not problems else "; ".join(problems)))
    for note in paper.notes:
        st.warning(note)
    if paper.blueprint.get("warning"):
        st.caption("Students see: " + paper.blueprint["warning"])
    sections = [s["name"] for s in paper.blueprint["sections"]]
    position = f"section_{paper_id}"
    index = min(st.session_state.get(position, 0), len(sections) - 1)
    index = st.selectbox("Section", range(len(sections)), index=index, format_func=lambda i: sections[i])
    st.session_state[position] = index
    section = sections[index]
    texts = passage_texts(course, str(CourseFiles(course, config.DATA_DIR).database))
    shown = [q for q in paper.questions if q["section"] == section]
    work_side, passage_side = st.columns([3, 2])
    with passage_side:
        st.markdown("**Passages given to the model, by topic**")
        for topic_id in dict.fromkeys(q["topic_id"] for q in shown):
            with st.expander(names.get(topic_id, topic_id)):
                for p in paper.passages.get(topic_id, []):
                    st.markdown(f"**[{p['number']}] {plain(p['file_name'])}, page {p['page']}**")
                    st.caption(lesson_view.source(p))
                    st.text(texts.get(p["chunk_id"], "(not in the local index any more)"))
    with work_side, st.form(f"review-{paper_id}-{section}"):
        decisions = []
        for n, q in enumerate(shown, start=1):
            with st.container(border=True):
                show_question(n, q, {p["number"]: p for p in paper.passages.get(q["topic_id"], [])},
                              names.get(q["topic_id"], q["topic_id"]))
                for note in q["notes"]:
                    st.warning(f"Check: {note}")
                key = q["question_id"]
                status = st.radio("Your decision", list(STATUSES), format_func=STATUSES.get, horizontal=True,
                                  key=f"status-{key}",
                                  index=list(STATUSES).index(q["status"]) if q["status"] in STATUSES else 0)
                note = st.text_input("Note (for a redo, say what to change; it goes into the prompt)",
                                     q["review_note"], key=f"note-{key}")
                decisions.append((q["question_id"], status, note.strip()))
        if st.form_submit_button("Save and next section"):
            missing = [qid for qid, status, note in decisions if status == mock.REDO and not note]
            if missing:
                st.session_state["message"] = ("error", "Not saved: a redo needs a note saying what to change ("
                                               + ", ".join(missing) + ").")
            else:
                changes = {qid: (status, note) for qid, status, note in decisions}
                updated = [dict(q, status=changes[q["question_id"]][0], review_note=changes[q["question_id"]][1])
                           if q["question_id"] in changes else q for q in paper.questions]
                mock.save(replace(paper, questions=updated), path)
                st.session_state["message"] = ("success", f"Saved {section} of {paper.title}.")
                st.session_state[position] = min(index + 1, len(sections) - 1)
            st.rerun()


def show_question(n: int, q: dict, passages: dict[int, dict], topic: str) -> None:
    st.markdown(f"**{n}. {q['question_id']}** · {KIND_NAMES.get(q['kind'], q['kind'])} · {q['marks']:g} marks"
                + (" (negative marking)" if q.get("negative") else "")
                + (" · one or more correct" if q.get("multiple") else "") + f" · {plain(topic)}")
    st.markdown(lines(q.get("text") or "(no text)"))
    solver = q.get("solver") or {}
    if q["kind"] in (plan.TRUEFALSE, plan.OPTIONS):
        correct = set(q.get("correct") or [])
        chosen = set(solver.get("chosen") or [])
        st.markdown("  \n".join(("✓ " if i in correct else "· ") + plain(option)
                                + ("  ← independent solver" if i in chosen else "")
                                for i, option in enumerate(q.get("options") or [])))
    elif q["kind"] == plan.NUMERICAL:
        values = solver.get("values") or []
        for i, part in enumerate(q.get("parts") or [], start=1):
            try:
                result = f"{calc.evaluate(part['expression']):.6g}"
            except calc.CalcError as error:
                result = f"cannot be calculated ({error})"
            other = f"{values[i - 1]:.6g}" if i <= len(values) else "no value"
            st.markdown(f"**Part {i}** ({part.get('marks', 0):g} marks): {lines(part.get('text') or '')}  \n"
                        f"Answer {part['answer']:.6g} {plain(part.get('unit') or '(no unit)')} · "
                        f"`{part['expression']}` → our calculator gives {result} · independent solver: {other}")
    else:
        st.markdown(f"**Model answer:** {lines(q.get('model_answer') or '')}")
        st.markdown("**Marking points:**  \n" + "  \n".join("· " + plain(p) for p in q.get("marking_points") or []))
    if solver.get("problem"):
        st.caption("Independent solver: " + plain(solver["problem"]))
    st.markdown(f"**Hint:** {lines(q.get('hint') or '')}  \n**Solution:** {lines(q.get('solution') or '')}")
    st.caption(cited(q.get("cites") or [], passages))


main()
