"""A page for reviewing and approving a course's files, one at a time (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/review_app.py

Only files approved here may be indexed in a later phase. Nothing is uploaded by
this page. Each decision is written to the review CSV as soon as it is saved.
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

YEARS = ("unknown", *(str(y) for y in range(date.today().year, 2014, -1)))
SHOW = {
    "all": "All files",
    "todo": "Not reviewed yet",
    "check": "Flagged: open and check first",
    "yes": "Approved",
}
FLAG_HELP = {
    "unchecked_scan": "has scanned or handwritten pages the program could not read",
    "email_address": "contains an email address",
    "roll_number": "may contain a roll number",
    "student_name": "may contain a student's name",
    "graded_answers": "may be a student's graded answer sheet",
    "archive_not_opened": "is an archive (zip) that was not opened",
    "unreadable": "could not be read at all",
    "not_checked": "has not been privacy-checked yet",
}


def main() -> None:
    st.set_page_config(page_title="PrepPath review", layout="wide")
    st.title("Review and approve")
    st.caption(
        "Decide which files PrepPath may use. Only files marked **Yes** can be "
        "indexed later. Nothing is uploaded from this page."
    )

    courses = load_courses(config.COURSES_FILE)
    code = st.selectbox("Course", sorted(courses))
    files = pipeline.CourseFiles(code, config.DATA_DIR)
    if not files.review_csv.exists():
        st.error(
            f"No review file yet. Run: python -m scripts.ingest review --course {code}"
        )
        return
    try:
        rows = review.load_review(files.review_csv)
    except review.ReviewFileError as error:
        st.error(str(error))
        return
    if not rows:
        st.info("The review file has no files.")
        return

    every = sorted(rows.values(), key=lambda r: (r["path"], r["drive_id"]))
    with Store(files.database) as store:
        local = {d.drive_id: d.local_path for d in store.documents(code)}
    _summary(every)
    for message_key, show in (("saved", st.success), ("problem", st.error)):
        if message := st.session_state.pop(message_key, None):
            show(message)

    show = st.radio(
        "Show",
        list(SHOW),
        format_func=SHOW.get,
        horizontal=True,
        key="show",
        on_change=page_tools.go,
        args=(0,),
    )
    ordered = [row for row in every if _matches(row, show)]
    if not ordered:
        st.info("No files to show here.")
        return
    st.session_state.setdefault("position", 0)
    st.session_state.setdefault("jump", 0)
    ids = [row["drive_id"] for row in ordered]
    if (target := st.session_state.pop("go_to_id", None)) in ids:
        page_tools.go(ids.index(target))
    position = min(st.session_state.position, len(ordered) - 1)
    page_tools.go(position)

    _navigation(ordered)
    row = ordered[position]
    left, right = st.columns([2, 3])
    with left:
        _details(row, position, len(ordered))
        _form(files.review_csv, row, ordered, position)
    with right:
        page_tools.preview(row["drive_link"], local.get(row["drive_id"]))
    _guide()


def _matches(row: dict, show: str) -> bool:
    if show == "todo":
        return not row["reviewed"]
    if show == "check":
        return review.needs_owner_check(row) and not review.approval_blockers(row)
    if show == "yes":
        return row["approved"] == review.YES
    return True


def _summary(rows: list[dict]) -> None:
    reviewed = sum(bool(r["reviewed"]) for r in rows)
    st.progress(reviewed / len(rows), text=f"{reviewed} of {len(rows)} files reviewed")
    approved, flagged, blocked = st.columns(3)
    approved.metric("Approved", sum(r["approved"] == review.YES for r in rows))
    flagged.metric(
        "Flagged, need a check",
        sum(review.needs_owner_check(r) and not review.approval_blockers(r)
            for r in rows),
    )
    blocked.metric("Cannot be approved", sum(bool(review.approval_blockers(r))
                                             for r in rows))
    if reviewed == len(rows):
        st.success("Every file is reviewed. You can close this page.")


def _mark(row: dict) -> str:
    if not row["reviewed"]:
        return "○"
    return "✓" if row["approved"] == review.YES else "✗"


def _navigation(ordered: list[dict]) -> None:
    st.selectbox(
        "Go to file (○ not reviewed, ✓ approved, ✗ kept out)",
        range(len(ordered)),
        format_func=lambda i: f"{_mark(ordered[i])} {i + 1}. {ordered[i]['path']}",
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
    unfinished = [i for i, row in enumerate(ordered) if not row["reviewed"]]
    skip.button(
        "Next not reviewed",
        on_click=page_tools.go,
        args=(page_tools.next_unfinished(unfinished, position),),
        disabled=not unfinished,
        width="stretch",
    )


def _details(row: dict, position: int, total: int) -> None:
    st.subheader(f"File {position + 1} of {total}")
    st.markdown(f"**{row['name']}**")
    st.caption(f"Folder: {row['path']}")

    blockers = review.approval_blockers(row)
    if blockers:
        st.error("Cannot be approved: " + "; ".join(blockers) + ".")
    flags = [f.strip() for f in row["flags"].split(";") if f.strip()]
    if review.needs_owner_check(row):
        lines = "\n".join(f"- {FLAG_HELP.get(f, f)}" for f in flags)
        st.warning(
            "Open the file and check it before approving. This file:\n" + lines
        )
    if row["change_note"]:
        st.info(row["change_note"])
    if row["duplicate_of"]:
        st.info(f"Exact copy of {row['duplicate_of']}.")
    if row["near_duplicates"]:
        st.info(f"Very similar to {row['near_duplicates']}.")

    guess = " · ".join(
        row[f"predicted_{f}"] or "unknown" for f in review.LABEL_FIELDS
    )
    st.caption(
        f"The rules guessed: {guess} (confidence {row['confidence'] or '-'}). "
        f"Why: {row['reason'] or '-'}"
    )


def _form(path: Path, row: dict, ordered: list[dict], position: int) -> None:
    drive_id = row["drive_id"]
    years = YEARS if (row["year"] or "unknown") in YEARS else (*YEARS, row["year"])
    defaults = {
        "doc_type": row["doc_type"],
        "exam_type": row["exam_type"],
        "year": row["year"] or "unknown",
        "approved": row["approved"],
        "notes": row["notes"],
        "checked": False,
    }
    for name, value in defaults.items():
        st.session_state.setdefault(f"{name}:{drive_id}", value)

    with st.form(f"form:{drive_id}", border=True):
        st.selectbox("What is it?", DOC_TYPES, key=f"doc_type:{drive_id}")
        st.selectbox("Which exam?", EXAM_TYPES, key=f"exam_type:{drive_id}")
        st.selectbox("Which year did the course run?", years, key=f"year:{drive_id}")
        st.radio(
            "Use this file in PrepPath?",
            (review.NO, review.YES),
            format_func=lambda v: "Yes, approve it" if v == review.YES
            else "No, keep it out",
            key=f"approved:{drive_id}",
            horizontal=True,
        )
        if review.needs_owner_check(row):
            st.checkbox(
                "I opened this file. It has no student names, roll numbers, marks "
                "or other private details.",
                key=f"checked:{drive_id}",
            )
        st.text_input("Notes (optional)", key=f"notes:{drive_id}")
        following = ordered[position + 1]["drive_id"] if position + 1 < len(
            ordered) else drive_id
        st.form_submit_button(
            "Save and next",
            type="primary",
            on_click=_save,
            args=(path, drive_id, following),
            width="stretch",
        )


def _save(path: Path, drive_id: str, following: str) -> None:
    values = {
        name: st.session_state[f"{name}:{drive_id}"]
        for name in ("doc_type", "exam_type", "year", "approved", "notes", "checked")
    }
    try:
        review.save_review_decision(path, drive_id, **values)
    except review.ReviewFileError as error:
        st.session_state.problem = str(error)
        return
    decision = "approved" if values["approved"] == review.YES else "kept out"
    st.session_state.saved = f"Saved: {decision}."
    st.session_state.go_to_id = following


def _guide() -> None:
    with st.expander("What to approve"):
        st.markdown(
            "- **Yes** for course material the instructor agreed to share: "
            "slides, notes, handouts, practice problems, papers and solutions.\n"
            "- **No** for textbooks, student submissions, anything with a "
            "student's name, roll number or marks, and files you are unsure about.\n"
            "- For a flagged file, open it first. Instructor names and emails in a "
            "handout are fine.\n"
            "- You can change a decision at any time. The labels can also be "
            "corrected here."
        )


main()
