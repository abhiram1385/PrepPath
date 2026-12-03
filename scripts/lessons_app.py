"""A page for reviewing a course's lessons, one topic at a time (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/lessons_app.py

Lessons come from `python -m scripts.lessons generate`. The lesson is shown as
students will see it, with the passages it cites beside it, so each claim can be
checked against the course material. Approve, reject, or mark "redo" with a note:
the next generate run writes a redo lesson again and gives the model your note.
Each save is written to data/lessons/<course>/<topic>.detailed.json at once.
Nothing is uploaded by this page.
"""

import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app import lesson_view  # noqa: E402
from preppath import config  # noqa: E402
from preppath.index.chunk_store import ChunkStore  # noqa: E402
from preppath.ingest.pipeline import CourseFiles  # noqa: E402
from preppath.lessons import lesson as lessons  # noqa: E402
from preppath.topics import graph  # noqa: E402

STATUSES = {lessons.UNREVIEWED: "Not reviewed yet", lessons.APPROVED: "Approve",
            lessons.REJECTED: "Reject (students never see it)",
            lessons.REDO: "Redo (the next generate run writes it again, with your note)"}
MARKS = {lessons.UNREVIEWED: "·", lessons.APPROVED: "✓", lessons.REJECTED: "✗", lessons.REDO: "↻"}


@st.cache_data(show_spinner=False)
def passage_texts(course: str, database: str) -> dict[str, str]:
    """Chunk ID -> text, from the local index (lessons keep only the chunk IDs)."""
    if not Path(database).is_file():
        return {}
    with ChunkStore(database) as store:
        return {c.chunk_id: c.text for c in store.chunks(course)}


def topic_order(course: str) -> tuple[list[str], dict[str, str]]:
    """Topic IDs in study order and their names, from the topic graph if there is one."""
    path = config.TOPICS_DIR / f"{course}.json"
    if not path.exists():
        return [], {}
    topic_graph = graph.load(path)
    names = {t.topic_id: t.name for t in topic_graph.topics}
    try:
        order = graph.study_order(topic_graph)
    except graph.GraphError:  # a prerequisite loop: keep the file order
        order = list(names)
    return order, names


def main() -> None:
    st.set_page_config(page_title="PrepPath lessons", layout="wide")
    st.title("Review the lessons")
    folder = config.LESSONS_DIR
    courses = sorted(p.name for p in folder.iterdir()
                     if p.is_dir() and any(p.glob("*.json"))) if folder.exists() else []
    if not courses:
        st.info("No lessons yet. Run: python -m scripts.lessons generate --course <code>")
        return
    course = st.selectbox("Course", courses)
    order, names = topic_order(course)
    found = {lessons.load(p).topic_id: p for p in sorted((folder / course).glob("*.json"))}
    ids = [t for t in order if t in found] + sorted(t for t in found if t not in order)
    items = {t: lessons.load(found[t]) for t in ids}

    kind, text = st.session_state.pop("message", (None, None))
    if kind:
        getattr(st, kind)(text)
    counts = {s: sum(i.status == s for i in items.values()) for s in STATUSES}
    st.progress(counts[lessons.APPROVED] / len(ids),
                text=f"{counts[lessons.APPROVED]} of {len(ids)} approved · "
                     f"{counts[lessons.REJECTED]} rejected · {counts[lessons.REDO]} to redo · "
                     f"{counts[lessons.UNREVIEWED]} not reviewed")

    index = min(st.session_state.get("index", 0), len(ids) - 1)
    labels = [f"{MARKS.get(items[t].status, '?')} {names.get(t, t)}"
              + (f"  ({len(items[t].notes)} notes)" if items[t].notes else "") for t in ids]
    index = st.selectbox("Go to topic", range(len(ids)), index=index, format_func=lambda i: labels[i])
    st.session_state["index"] = index
    topic_id = ids[index]
    item = items[topic_id]

    st.subheader(names.get(topic_id, topic_id))
    st.caption(f"ID: {topic_id} · {item.version} version · {item.model or 'no model'} · "
               f"generated {item.generated} · {len(item.passages)} passages")
    for note in item.notes:
        st.warning(f"Check: {note}")
    texts = passage_texts(course, str(CourseFiles(course, config.DATA_DIR).database))
    lesson_side, passage_side = st.columns([3, 2])
    with lesson_side:
        lesson_view.show(item.content, item.passages, key=topic_id)
    with passage_side:
        st.markdown("**Passages given to the model**")
        for p in item.passages:
            with st.expander(f"[{p['number']}] {p['file_name']}, page {p['page']}"):
                st.caption(lesson_view.source(p))
                st.text(texts.get(p["chunk_id"], "(not in the local index any more)"))

    with st.form(f"review-{topic_id}"):
        status = st.radio("Your decision", list(STATUSES), format_func=STATUSES.get,
                          index=list(STATUSES).index(item.status) if item.status in STATUSES else 0)
        note = st.text_area("Note (for a redo, say what to change; it goes into the prompt)",
                            item.review_note)
        if st.form_submit_button("Save and next"):
            if status == lessons.REDO and not note.strip():
                st.session_state["message"] = ("error", "Not saved: a redo needs a note saying "
                                                        "what to change.")
            else:
                lessons.save(replace(item, status=status, review_note=note.strip()), found[topic_id])
                st.session_state["message"] = ("success", f"Saved {names.get(topic_id, topic_id)}: "
                                                          f"{status}.")
                st.session_state["index"] = min(index + 1, len(ids) - 1)
            st.rerun()


main()
