"""A page for checking typed transcripts against the original pages (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/transcripts_app.py

Handwriting that OCR cannot read can be typed out (preppath/index/transcript.py).
Here each typed page is shown next to a picture of the original page. A
transcript counts only after the owner marks it checked; then the next index
run uses it. Nothing is uploaded from this page.

Transcript text is document text, so it is shown as plain text, never as Markdown.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from preppath import config  # noqa: E402
from preppath.index import transcript  # noqa: E402
from preppath.ingest import pipeline, review  # noqa: E402
from preppath.ingest.courses import load_courses  # noqa: E402
from preppath.ingest.store import Store  # noqa: E402
from scripts import page_tools  # noqa: E402


def main() -> None:
    st.set_page_config(page_title="PrepPath transcripts", layout="wide")
    st.title("Transcripts")
    st.caption(
        "Typed versions of handwritten pages. Compare each typed page with the original; "
        "a transcript is used only after you mark it checked. Nothing is uploaded here."
    )
    courses = load_courses(config.COURSES_FILE)
    code = st.selectbox("Course", sorted(courses))
    files = pipeline.CourseFiles(code, config.DATA_DIR)
    if not files.review_csv.exists() or not files.database.exists():
        st.info("No review file for this course yet.")
        return
    try:
        rows = review.load_review(files.review_csv)
    except review.ReviewFileError as error:
        st.error(str(error))
        return
    folder = files.data_dir / config.TRANSCRIPTS_DIR.name
    found = transcripts_of(rows, folder)
    if not found:
        st.info(f"No transcripts for {code}. They go in {folder} (see docs/indexing.md).")
        return
    checked = sum(1 for _, typed, _ in found if typed and typed.checked)
    st.progress(checked / len(found), text=f"{checked} of {len(found)} transcripts checked")

    labels = [f"{'✓' if typed and typed.checked else '○'} {row['path']}" for row, typed, _ in found]
    index = st.selectbox("Transcript (○ not checked yet, ✓ checked)", range(len(found)),
                         format_func=lambda i: labels[i])
    row, typed, error = found[index]
    if error:
        st.error(f"This transcript cannot be used: {error}")
        return
    with Store(files.database) as store:
        local = {d.drive_id: d.local_path for d in store.documents(code)}.get(row["drive_id"])
    path = page_tools.open_buttons(row["drive_link"], local)
    if not row["approved"] == review.YES:
        st.warning("This file is not approved, so its transcript is not used either.")
    _check_buttons(typed)

    for page in sorted(typed.pages):
        st.subheader(f"Page {page}")
        left, right = st.columns(2)
        with left:
            st.caption("Typed")
            st.text("\n\n".join(block.text for block in typed.pages[page]))
        with right:
            st.caption("Original")
            image = page_tools.page_image(str(path), page, path.stat().st_mtime) if path else None
            if image:
                st.image(image, width="stretch")
            else:
                st.info("No picture of this page.")


def transcripts_of(rows: dict, folder: Path) -> list[tuple[dict, transcript.Transcript | None, str]]:
    """(review row, transcript or None, error) for every file of the course that has one."""
    found = []
    for row in sorted(rows.values(), key=lambda r: r["path"]):
        try:
            typed = transcript.load(row["sha256"], folder) if row["sha256"] else None
        except transcript.TranscriptError as error:
            found.append((row, None, str(error)))
            continue
        if typed:
            found.append((row, typed, ""))
    return found


def _check_buttons(typed: transcript.Transcript) -> None:
    if typed.checked:
        st.success("Checked: the next index run uses this transcript.")
        st.button("Mark as not checked", on_click=transcript.set_checked, args=(typed.path, False))
    else:
        st.info("Not checked yet: the index ignores it until you mark it checked.")
        st.button("I compared every page: mark as checked", type="primary",
                  on_click=transcript.set_checked, args=(typed.path, True))
    st.caption("After checking, run the pipeline again so the index uses it: "
               "python -m scripts.pipeline run --course <code> --from index")


if __name__ == "__main__":
    main()
