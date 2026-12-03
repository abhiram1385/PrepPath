"""A page for reviewing a course's practice material, one topic at a time (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/practice_app.py

Two kinds of material, both written by Gemini and checked by our code:

- Generated questions (`python -m scripts.practice generate`): each is shown with
  its correct option or answer, our calculator's result for its expression, the
  hint ladder and the passages it cites.
- Past-paper hints (`python -m scripts.practice hints`): the paper's question and
  answer key are shown beside the hint and next step, so you can see whether the
  hint gives the answer away.

Decide each one: approve, reject, or redo with a note (the next generate or hints
run writes it again and gives the model your note). Only approved ones are
published. Saving writes the topic's file under data/practice/<course>/ at once.
Nothing is uploaded by this page.
"""

import sys
from dataclasses import asdict, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app import lesson_view  # noqa: E402
from app.chat_page import plain  # noqa: E402
from app.study import lines  # noqa: E402
from preppath import config  # noqa: E402
from preppath.index.chunk_store import ChunkStore  # noqa: E402
from preppath.ingest.pipeline import CourseFiles  # noqa: E402
from preppath.practice import calc  # noqa: E402
from preppath.practice import hints as pyq_hints  # noqa: E402
from preppath.practice import questions as practice  # noqa: E402
from preppath.topics import graph, papers  # noqa: E402

GENERATED, HINTS = "Generated questions", "Past-paper hints"
STATUSES = {practice.UNREVIEWED: "Not reviewed yet", practice.APPROVED: "Approve",
            practice.REJECTED: "Reject (students never see it)",
            practice.REDO: "Redo (the next run writes it again, with your note)"}
MARKS = {practice.UNREVIEWED: "·", practice.APPROVED: "✓", practice.REJECTED: "✗", practice.REDO: "↻"}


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
    if topic_graph is None:
        return [], {}
    names = {t.topic_id: t.name for t in topic_graph.topics}
    try:
        return graph.study_order(topic_graph), names
    except graph.GraphError:  # a prerequisite loop: keep the file order
        return list(names), names


def past_questions(course: str, topic_graph) -> dict[str, dict]:
    """The reviewed past-paper questions by ID (text and answer key, for the hints)."""
    path = config.TOPICS_DIR / f"{course}_questions.csv"
    if topic_graph is None or not path.exists():
        return {}
    return {q.question_id: asdict(q) for q in papers.load_questions(path, topic_graph)}


def topic_mark(statuses: list[str]) -> str:
    """✓ when all are approved or rejected, ↻ when any is to redo, otherwise ·."""
    if any(s == practice.REDO for s in statuses):
        return MARKS[practice.REDO]
    if statuses and all(s in (practice.APPROVED, practice.REJECTED) for s in statuses):
        return MARKS[practice.APPROVED]
    return MARKS[practice.UNREVIEWED]


def main() -> None:
    st.set_page_config(page_title="PrepPath practice", layout="wide")
    st.title("Review the practice material")
    folder = config.PRACTICE_DIR
    courses = sorted(p.name for p in folder.iterdir()
                     if p.is_dir() and any(p.rglob("*.json"))) if folder.exists() else []
    if not courses:
        st.info("No practice material yet. Run: python -m scripts.practice generate --course <code>")
        return
    course = st.selectbox("Course", courses)
    kind = st.radio("Material", [GENERATED, HINTS], horizontal=True, key="kind")
    topic_graph = course_graph(course)
    order, names = topic_order(topic_graph)
    if kind == GENERATED:
        found = {practice.load(p).topic_id: p for p in sorted((folder / course).glob("*.json"))}
        load, save, entries = practice.load, practice.save, "questions"
    else:
        found = {pyq_hints.load(p).topic_id: p for p in sorted((folder / course / "pyq_hints").glob("*.json"))}
        load, save, entries = pyq_hints.load, pyq_hints.save, "hints"
    if not found:
        st.info("Nothing to review yet. Run: python -m scripts.practice "
                + ("generate" if kind == GENERATED else "hints") + f" --course {course}")
        return
    ids = [t for t in order if t in found] + sorted(t for t in found if t not in order)
    items = {t: load(found[t]) for t in ids}

    message_kind, text = st.session_state.pop("message", (None, None))
    if message_kind:
        getattr(st, message_kind)(text)
    statuses = [e["status"] for i in items.values() for e in getattr(i, entries)]
    approved = statuses.count(practice.APPROVED)
    st.progress(approved / len(statuses) if statuses else 0.0,
                text=f"{approved} of {len(statuses)} approved · {statuses.count(practice.REJECTED)} rejected · "
                     f"{statuses.count(practice.REDO)} to redo · {statuses.count(practice.UNREVIEWED)} not reviewed")

    position = f"index_{kind}"
    index = min(st.session_state.get(position, 0), len(ids) - 1)
    labels = []
    for t in ids:
        own = getattr(items[t], entries)
        flagged = sum(bool(e["notes"]) for e in own)
        labels.append(f"{topic_mark([e['status'] for e in own])} {names.get(t, t)} ({len(own)}"
                      + (f", {flagged} with notes" if flagged else "") + ")")
    index = st.selectbox("Go to topic", range(len(ids)), index=index, format_func=lambda i: labels[i])
    st.session_state[position] = index
    topic_id = ids[index]
    item = items[topic_id]

    st.subheader(names.get(topic_id, topic_id))
    st.caption(f"ID: {topic_id} · {item.model or 'no model'} · generated {item.generated} · "
               f"{len(item.passages)} passages")
    for note in item.notes:
        st.warning(f"Topic: {note}")
    texts = passage_texts(course, str(CourseFiles(course, config.DATA_DIR).database))
    by_number = {p["number"]: p for p in item.passages}
    work_side, passage_side = st.columns([3, 2])
    with passage_side:
        st.markdown("**Passages given to the model**")
        for p in item.passages:
            with st.expander(f"[{p['number']}] {p['file_name']}, page {p['page']}"):
                st.caption(lesson_view.source(p))
                st.text(texts.get(p["chunk_id"], "(not in the local index any more)"))
    with work_side, st.form(f"review-{kind}-{topic_id}"):
        papers_by_id = past_questions(course, topic_graph) if kind == HINTS else {}
        decisions = []
        for n, entry in enumerate(getattr(item, entries), start=1):
            with st.container(border=True):
                if kind == GENERATED:
                    show_question(n, entry, by_number)
                else:
                    show_hint(n, entry, papers_by_id.get(entry["question_id"]), by_number)
                for note in entry["notes"]:
                    st.warning(f"Check: {note}")
                key = f"{kind}-{entry['question_id']}"
                status = st.radio("Your decision", list(STATUSES), format_func=STATUSES.get, horizontal=True,
                                  key=f"status-{key}",
                                  index=list(STATUSES).index(entry["status"]) if entry["status"] in STATUSES else 0)
                note = st.text_input("Note (for a redo, say what to change; it goes into the prompt)",
                                     entry["review_note"], key=f"note-{key}")
                decisions.append((entry, status, note.strip()))
        if st.form_submit_button("Save and next"):
            missing = [e["question_id"] for e, status, note in decisions if status == practice.REDO and not note]
            if missing:
                st.session_state["message"] = ("error", "Not saved: a redo needs a note saying what to change ("
                                               + ", ".join(missing) + ").")
            else:
                updated = [dict(e, status=status, review_note=note) for e, status, note in decisions]
                changed = (replace(item, questions=updated, notes=practice.topic_notes(updated))
                           if kind == GENERATED else replace(item, hints=updated))
                save(changed, found[topic_id])
                st.session_state["message"] = ("success", f"Saved {names.get(topic_id, topic_id)}.")
                st.session_state[position] = min(index + 1, len(ids) - 1)
            st.rerun()


def show_question(n: int, q: dict, passages: dict[int, dict]) -> None:
    label = ("quick multiple choice" if q.get("quick") else "multiple choice") if q["kind"] == practice.MCQ \
        else "numerical"
    st.markdown(f"**{n}. {q['question_id']}** · {label}")
    st.markdown(lines(q["text"]))
    if q["kind"] == practice.MCQ:
        st.markdown("  \n".join(("✓ " if i == q["correct"] else "· ") + plain(option)
                                for i, option in enumerate(q["options"])))
    else:
        try:
            result = f"{calc.evaluate(q['expression']):.6g}"
        except calc.CalcError as error:
            result = f"cannot be calculated ({error})"
        st.markdown(f"**Answer:** {q['answer']:.6g} {plain(q.get('unit') or '(no unit)')}  \n"
                    f"**Expression:** `{q['expression']}` → our calculator gives {result}")
    st.markdown(f"**Hint:** {lines(q['hint'])}  \n**Next step:** {lines(q['next_step'])}  \n"
                f"**Full solution:** {lines(q['solution'])}")
    st.caption(cited(q["cites"], passages))


def show_hint(n: int, h: dict, question: dict | None, passages: dict[int, dict]) -> None:
    if question is None:
        st.markdown(f"**{n}. {h['question_id']}** (no longer in the questions file)")
    else:
        st.markdown(f"**{n}. {h['question_id']}** · {plain(question['file_name'])}, page {question['page']}, "
                    f"question {plain(question['number'])}")
        st.markdown(lines(question["text"]))
        answer = question["solution"].strip()
        st.caption("The paper's answer (never sent to the model): " + (plain(answer) if answer else "none"))
    st.markdown(f"**Hint:** {lines(h['hint'])}  \n**Next step:** {lines(h['next_step'])}")
    st.caption(cited(h["cites"], passages))


def cited(numbers: list[int], passages: dict[int, dict]) -> str:
    found = [passages[n] for n in numbers if n in passages]
    if not found:
        return "Cites no passage."
    return "Cites: " + "; ".join(rf"\[{p['number']}\] " + plain(f"{p['file_name']}, page {p['page']}")
                                 for p in found)


main()
