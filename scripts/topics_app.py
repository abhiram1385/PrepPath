"""A page for reviewing a course's topic graph, one topic at a time (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/topics_app.py

The graph comes from `python -m scripts.topics draft`. Each save is written to
data/topics/<course>.json at once. A save that would add a problem, such as a
prerequisite loop, is refused. Nothing is uploaded by this page.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from preppath import config  # noqa: E402
from preppath.index.chunk_store import ChunkStore  # noqa: E402
from preppath.ingest.courses import load_courses  # noqa: E402
from preppath.ingest.pipeline import CourseFiles  # noqa: E402
from preppath.topics import draft, graph  # noqa: E402
from preppath.topics.graph import Topic  # noqa: E402

NEW_UNIT = "(a new unit)"


def topics_path(course: str) -> Path:
    return config.TOPICS_DIR / f"{course}.json"


@st.cache_data(show_spinner=False)
def lecture_links(course: str, database: str) -> dict[str, str]:
    """Lecture file name -> Drive link, from the indexed chunks."""
    if not Path(database).is_file():
        return {}
    with ChunkStore(database) as store:
        chunks = store.chunks(course)
    links = {}
    for chunk in chunks:
        if chunk.doc_type in config.TOPIC_SOURCE_TYPES:
            links.setdefault(draft.clean_name(chunk.name),
                             f"https://drive.google.com/file/d/{chunk.drive_id}/view")
    return dict(sorted(links.items()))


def save_if_no_new_problems(old: graph.TopicGraph, new: graph.TopicGraph, path: Path) -> bool:
    """Save `new` unless it has a problem that `old` did not have."""
    added = [p for p in graph.problems(new) if p not in graph.problems(old)]
    if added:
        st.session_state["message"] = ("error", "Not saved: " + " ".join(added))
        return False
    graph.save(new, path, allow_problems=True)
    return True


def main() -> None:
    st.set_page_config(page_title="PrepPath topics", layout="wide")
    st.title("Review the topic graph")
    courses = sorted(code for code in load_courses(config.COURSES_FILE)
                     if topics_path(code).exists())
    if not courses:
        st.info("No topic graph yet. Run: python -m scripts.topics draft --course <code>")
        return
    course = st.selectbox("Course", courses)
    path = topics_path(course)
    current = graph.load(path)
    links = lecture_links(course, str(CourseFiles(course, config.DATA_DIR).database))

    kind, text = st.session_state.pop("message", (None, None))
    if kind:
        getattr(st, kind)(text)
    _overview(current)
    if not current.topics:
        st.info("The graph has no topics. Add one below.")
    else:
        _one_topic(current, path, links)
    _add_topic(current, path)


def _overview(current: graph.TopicGraph) -> None:
    reviewed = sum(t.reviewed for t in current.topics)
    total = max(len(current.topics), 1)
    st.progress(reviewed / total, text=f"{reviewed} of {len(current.topics)} topics reviewed")
    st.caption(current.source)
    found = graph.problems(current)
    for problem in found:
        st.error(problem)
    with st.expander(f"Notes from the draft ({len(current.notes)})"):
        for note in current.notes:
            st.write(f"- {note}")
    if not found:
        names = current.by_id()
        with st.expander("Study order (prerequisites first)"):
            st.write(" → ".join(names[t].name for t in graph.study_order(current)))


def _one_topic(current: graph.TopicGraph, path: Path, links: dict[str, str]) -> None:
    topics = current.topics
    index = min(st.session_state.get("index", 0), len(topics) - 1)
    labels = [("✓ " if t.reviewed else "· ") + f"{t.name}  ({t.unit})" for t in topics]
    index = st.selectbox("Go to topic", range(len(topics)), index=index,
                         format_func=lambda i: labels[i])
    st.session_state["index"] = index
    topic = topics[index]
    names = {t.topic_id: t.name for t in topics}
    needed_by = [t.name for t in topics if topic.topic_id in t.prerequisites]

    st.subheader(topic.name)
    st.caption(f"ID: {topic.topic_id} · needed by: {', '.join(needed_by) or 'no topic'}")
    for name in topic.lectures:
        if name in links:
            st.markdown(f"- [{name}]({links[name]})")
        else:
            st.markdown(f"- {name}")

    units = list(dict.fromkeys(t.unit for t in topics))
    with st.form(f"topic-{topic.topic_id}"):
        name = st.text_input("Name", topic.name)
        unit = st.selectbox("Unit", [*units, NEW_UNIT], index=units.index(topic.unit))
        new_unit = st.text_input("New unit name (only if you chose a new unit)")
        description = st.text_area("What it covers (one sentence)", topic.description)
        others = [t.topic_id for t in topics if t.topic_id != topic.topic_id]
        prerequisites = st.multiselect(
            "Prerequisites: topics a student must understand first", others,
            default=[p for p in topic.prerequisites if p in others],
            format_func=lambda tid: names[tid])
        lecture_names = list(dict.fromkeys([*links, *topic.lectures]))
        lectures = st.multiselect("Lecture files that teach it", lecture_names,
                                  default=topic.lectures)
        reviewed = st.checkbox("Reviewed: this topic is right", value=topic.reviewed)
        if st.form_submit_button("Save and next"):
            edited = Topic(topic.topic_id, name.strip(),
                           new_unit.strip() if unit == NEW_UNIT else unit,
                           description.strip(), prerequisites, lectures, reviewed)
            new = graph.TopicGraph(current.course_code,
                                   [edited if t is topic else t for t in topics],
                                   current.source, current.notes)
            if save_if_no_new_problems(current, new, path):
                st.session_state["message"] = ("success", f"Saved {edited.name}.")
                st.session_state["index"] = min(index + 1, len(topics) - 1)
            st.rerun()

    confirm = st.checkbox("I want to delete this topic (links to it are removed too)",
                          key=f"delete-{topic.topic_id}")
    if st.button("Delete topic", disabled=not confirm):
        kept = [Topic(t.topic_id, t.name, t.unit, t.description,
                      [p for p in t.prerequisites if p != topic.topic_id], t.lectures, t.reviewed)
                for t in topics if t is not topic]
        new = graph.TopicGraph(current.course_code, kept, current.source, current.notes)
        if save_if_no_new_problems(current, new, path):
            st.session_state["message"] = ("success", f"Deleted {topic.name}.")
            st.session_state["index"] = max(index - 1, 0)
        st.rerun()


def _add_topic(current: graph.TopicGraph, path: Path) -> None:
    with st.expander("Add a topic"), st.form("add-topic", clear_on_submit=True):
        name = st.text_input("Name of the new topic")
        unit = st.text_input("Unit")
        if st.form_submit_button("Add"):
            topic_id = graph.slug(name)
            if not topic_id or not unit.strip():
                st.session_state["message"] = ("error", "Not added: give a name and a unit.")
            elif topic_id in current.by_id():
                st.session_state["message"] = ("error", f"Not added: {name!r} exists already.")
            else:
                new = graph.TopicGraph(current.course_code,
                                       [*current.topics, Topic(topic_id, name.strip(), unit.strip(), "")],
                                       current.source, current.notes)
                if save_if_no_new_problems(current, new, path):
                    st.session_state["message"] = ("success", f"Added {name}. Fill in its details.")
                    st.session_state["index"] = len(new.topics) - 1
            st.rerun()


main()
