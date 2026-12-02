"""A page for hand-labelling a course's files, one at a time (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/label_app.py

It never shows what the rules predicted, so the labels stay a fair test.
Each answer is written to the label sheet as soon as it is saved.
"""

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from preppath import config  # noqa: E402
from preppath.ingest import pipeline, review  # noqa: E402
from preppath.ingest.courses import load_courses  # noqa: E402
from preppath.ingest.models import DOC_TYPES, EXAM_TYPES  # noqa: E402
from preppath.ingest.store import Store  # noqa: E402
from scripts import page_tools  # noqa: E402

FIELDS = ("doc_type", "exam_type", "year")
YEARS = ("", "unknown", *(str(y) for y in range(date.today().year, 2014, -1)))

DOC_TYPE_HELP = {
    "lecture_notes": "class notes or lecture PDFs",
    "slides": "PowerPoint-style slides",
    "book": "a textbook",
    "pyq": "an exam or quiz paper with NO answers",
    "assignment": "assignment questions",
    "solution": "anything that contains answers or solutions",
    "tutorial": "practice problems or tutorial sheets without answers",
    "lab": "lab manual or report",
    "handout": "course handout or syllabus",
    "other": "anything else",
    "unknown": "you cannot tell",
}
EXAM_TYPE_HELP = {
    "midsem": "mid-semester exam, or lectures before the mid-sem",
    "endsem": "end-semester exam, or lectures after the mid-sem",
    "quiz": "a quiz",
    "none": "not for one exam (practice problems, assignments, handouts...)",
    "unknown": "you cannot tell",
}


def main() -> None:
    st.set_page_config(page_title="PrepPath labels", layout="wide")
    st.title("Hand labels")
    st.caption(
        "Label what you see in each file. The program's guesses are hidden on "
        "purpose, so your labels are a fair test of them."
    )

    courses = load_courses(config.COURSES_FILE)
    code = st.selectbox("Course", sorted(courses))
    files = pipeline.CourseFiles(code, config.DATA_DIR)
    if not files.label_sheet.exists():
        st.error(f"No label sheet yet. Run: python -m scripts.ingest run --course {code}")
        return
    try:
        rows = review.load_label_sheet(files.label_sheet)
    except review.ReviewFileError as error:
        st.error(str(error))
        return
    if not rows:
        st.info("The label sheet has no files.")
        return

    ordered = sorted(rows.values(), key=lambda r: (r["path"], r["drive_id"]))
    with Store(files.database) as store:
        local = {d.drive_id: d.local_path for d in store.documents(code)}

    done = [all(row[f] for f in FIELDS) for row in ordered]
    if "position" not in st.session_state:
        st.session_state.position = done.index(False) if False in done else 0
        st.session_state.jump = st.session_state.position
    position = min(st.session_state.position, len(ordered) - 1)

    st.progress(
        sum(done) / len(done), text=f"{sum(done)} of {len(done)} files labelled"
    )
    if all(done):
        st.success("All files are labelled. You can close this page.")
    for message_key, show in (("saved", st.success), ("problem", st.error)):
        if message := st.session_state.pop(message_key, None):
            show(message)

    _navigation(ordered, done)
    row = ordered[position]
    left, right = st.columns([2, 3])
    with left:
        _form(files.label_sheet, row, position, ordered, done)
    with right:
        page_tools.preview(row["drive_link"], local.get(row["drive_id"]))
    _guide()


def _navigation(ordered: list[dict], done: list[bool]) -> None:
    def label(index: int) -> str:
        mark = "✓" if done[index] else "○"
        return f"{mark} {index + 1}. {ordered[index]['path']}"

    st.selectbox(
        "Go to file",
        range(len(ordered)),
        format_func=label,
        key="jump",
        on_change=lambda: page_tools.go(st.session_state.jump),
    )
    back, forward, skip = st.columns(3)
    position = st.session_state.position
    back.button(
        "← Back",
        on_click=page_tools.go,
        args=(max(position - 1, 0),),
        disabled=position == 0,
        width="stretch",
    )
    forward.button(
        "Next →",
        on_click=page_tools.go,
        args=(min(position + 1, len(ordered) - 1),),
        disabled=position == len(ordered) - 1,
        width="stretch",
    )
    unfinished = [i for i, finished in enumerate(done) if not finished]
    skip.button(
        "Next unlabelled",
        on_click=page_tools.go,
        args=(page_tools.next_unfinished(unfinished, position),),
        disabled=not unfinished,
        width="stretch",
    )


def _form(sheet: Path, row: dict, position: int, ordered, done) -> None:
    drive_id = row["drive_id"]
    st.subheader(f"File {position + 1} of {len(ordered)}")
    st.markdown(f"**{row['name']}**")
    st.caption(f"Folder: {row['path']}")

    # Each file has its own widget keys, so the boxes show that file's answers.
    choices = {
        "doc_type": ("", *DOC_TYPES),
        "exam_type": ("", *EXAM_TYPES),
        "year": YEARS if row["year"] in YEARS else (*YEARS, row["year"]),
    }
    for name in (*FIELDS, "notes"):
        st.session_state.setdefault(f"{name}:{drive_id}", row[name])

    with st.form(f"form:{drive_id}", border=True):
        st.selectbox(
            "What is it?",
            choices["doc_type"],
            key=f"doc_type:{drive_id}",
            format_func=lambda v: f"{v} — {DOC_TYPE_HELP[v]}" if v else "choose…",
        )
        st.selectbox(
            "Which exam?",
            choices["exam_type"],
            key=f"exam_type:{drive_id}",
            format_func=lambda v: f"{v} — {EXAM_TYPE_HELP[v]}" if v else "choose…",
        )
        st.selectbox(
            "Which year did the course run?",
            choices["year"],
            key=f"year:{drive_id}",
            format_func=lambda v: v or "choose…",
            help="CE 361 runs July to November, so pick the year of that offering.",
        )
        st.text_input("Notes (optional)", key=f"notes:{drive_id}")
        st.form_submit_button(
            "Save and next",
            type="primary",
            on_click=_save,
            args=(sheet, drive_id, position, len(ordered)),
            width="stretch",
        )


def _save(sheet: Path, drive_id: str, position: int, total: int) -> None:
    values = {name: st.session_state[f"{name}:{drive_id}"] for name in (*FIELDS, "notes")}
    missing = [name for name in FIELDS if not values[name]]
    if missing:
        st.session_state.problem = (
            "Not saved: please choose " + ", ".join(missing) + " (or 'unknown')."
        )
        return
    try:
        review.save_hand_label(sheet, drive_id, **values)
    except review.ReviewFileError as error:
        st.session_state.problem = str(error)
        return
    st.session_state.saved = f"Saved file {position + 1}."
    page_tools.go(min(position + 1, total - 1))


def _guide() -> None:
    with st.expander("How to choose"):
        st.markdown(
            "- **pyq** is a paper with questions only. If it has answers, it is "
            "**solution**.\n"
            "- Exam papers and their solutions get **midsem**, **endsem** or "
            "**quiz**.\n"
            "- Lecture slides and notes get the exam they are for: before the "
            "mid-sem is **midsem**, after it is **endsem**.\n"
            "- Everything else gets **none**.\n"
            "- **Year** is the year the course ran. CE 361 runs July to November, "
            "so a 2024 mid-sem is **2024**.\n"
            "- If you cannot tell, choose **unknown**. That is a fine answer."
        )


main()
