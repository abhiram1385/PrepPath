"""A page for checking a course's chunks against the pages they came from (laptop only).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/chunks_app.py

Pick an approved file, then a page: the chunks cut from that page are shown on
the left and a picture of the page on the right, so each chunk can be traced to
its page. Chunks are read from the local database, never from the search index,
and nothing is changed or uploaded by this page.

Chunk text is document text, so it is shown as plain text, never as Markdown.
"""

import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from preppath import config  # noqa: E402
from preppath.index import pipeline as index_pipeline  # noqa: E402
from preppath.index.chunk_store import ChunkStore  # noqa: E402
from preppath.index.models import POOR_FLAGS, Chunk, PageQuality  # noqa: E402
from preppath.ingest import pipeline, review  # noqa: E402
from preppath.ingest.courses import load_courses  # noqa: E402
from preppath.ingest.store import Store  # noqa: E402
from scripts import page_tools  # noqa: E402

FLAG_HELP = {
    "ocr": "read by text recognition (OCR), because the page had no text layer; "
    "small mistakes are possible",
    "empty": "no text was found on this page",
    "little_text": "very little text was found on this page",
    "garbled": "text recognition probably failed; check the picture",
}


@dataclass
class FileView:
    """One approved file: its chunks and how well each page was read."""

    drive_id: str
    row: dict
    local_path: str | None
    chunks: list[Chunk]
    page_count: int
    flags: dict[int, list[str]] = field(default_factory=dict)  # page -> flags

    @property
    def poor_pages(self) -> list[int]:
        return sorted(p for p, f in self.flags.items() if any(x in POOR_FLAGS for x in f))

    def chunks_on(self, page: int) -> list[Chunk]:
        return [c for c in self.chunks if c.page == page]


def main() -> None:
    st.set_page_config(page_title="PrepPath chunks", layout="wide")
    st.title("Chunks")
    st.caption(
        "See how each approved file was cut into chunks, and check every chunk "
        "against the page it came from. Nothing is changed or uploaded here."
    )

    courses = load_courses(config.COURSES_FILE)
    code = st.selectbox("Course", sorted(courses))
    files = pipeline.CourseFiles(code, config.DATA_DIR)
    run_index = f"python -m scripts.index run --course {code}"
    if not files.review_csv.exists() or not files.database.exists():
        st.error(f"No review file yet. Run: python -m scripts.ingest review --course {code}")
        return
    try:
        rows = review.load_review(files.review_csv)
        approved = review.approved_documents(files.review_csv)
    except review.ReviewFileError as error:
        st.error(str(error))
        return
    if not approved:
        st.info("No approved files yet. Approve files on the review page first.")
        return

    views = _file_views(code, files, rows, approved)
    shown = [v for v in views if v.chunks or v.page_count]
    _summary(shown)
    if missing := len(views) - len(shown):
        st.warning(f"{missing} approved file(s) have no chunks yet. Run: {run_index}")
    if not shown:
        return

    only_poor = st.checkbox("Only files with poorly read pages", key="only_poor")
    shown = [v for v in shown if v.poor_pages or not only_poor]
    if not shown:
        st.info("No file has poorly read pages.")
        return
    view = _choose_file(shown)
    if not view.chunks:
        st.warning(f"This file has no chunks yet. Run: {run_index}")
    if not view.page_count:
        st.info("This file has no pages.")
        return

    page = _choose_page(view)
    left, right = st.columns([2, 3])
    with left:
        _page_chunks(view, page)
    with right:
        _page_picture(view, page)
    _guide()


def _file_views(code, files, rows, approved) -> list[FileView]:
    """Every approved file, with only the chunks of its approved version."""
    with Store(files.database) as store:
        local = {d.drive_id: d.local_path for d in store.documents(code)}
    with ChunkStore(files.database) as chunk_store:
        everything = chunk_store.chunks(code)
    cache_dir = files.data_dir / config.PARSED_DIR.name

    views = []
    for drive_id, sha256 in approved.items():
        chunks = [c for c in everything if c.drive_id == drive_id and c.sha256 == sha256]
        parsed = _pages(sha256, str(cache_dir), _modified(cache_dir / f"{sha256}.json"))
        if parsed:
            page_count, qualities = parsed
            flags = {q.page: list(q.flags) for q in qualities}
        else:  # no cached parse: use what the chunks remember about their pages
            page_count = max((c.page for c in chunks), default=0)
            flags = {c.page: list(c.quality) for c in chunks}
        views.append(
            FileView(drive_id, rows[drive_id], local.get(drive_id), chunks, page_count, flags)
        )
    return sorted(views, key=lambda v: (v.row["path"], v.drive_id))


@st.cache_data(max_entries=500, show_spinner=False)
def _pages(sha256: str, cache_dir: str, modified: float) -> tuple[int, list[PageQuality]] | None:
    """Page count and page quality from the cached parse, or None if not parsed."""
    parsed = index_pipeline.load_parsed(sha256, Path(cache_dir))
    return (parsed.page_count, parsed.pages) if parsed else None


def _modified(path: Path) -> float:
    return path.stat().st_mtime if path.is_file() else 0.0


def _summary(views: list[FileView]) -> None:
    pages = sum(v.page_count for v in views)
    poor = sum(len(v.poor_pages) for v in views)
    chunks = sum(len(v.chunks) for v in views)
    st.markdown(
        f"**{len(views)}** files · **{pages}** pages · "
        f"**{poor}** poorly read pages · **{chunks}** chunks"
    )


def _choose_file(views: list[FileView]) -> FileView:
    by_id = {v.drive_id: v for v in views}
    if st.session_state.get("file") not in by_id:  # first visit, or filter changed
        st.session_state.file = views[0].drive_id

    def label(drive_id: str) -> str:
        view = by_id[drive_id]
        mark = "⚠" if view.poor_pages else "✓"
        return f"{mark} {view.row['path']} ({len(view.chunks)} chunks)"

    drive_id = st.selectbox(
        "File (✓ every page read well, ⚠ some pages poorly read)",
        list(by_id),
        format_func=label,
        key="file",
    )
    view = by_id[drive_id]
    year = view.row["year"] or "unknown"
    st.caption(
        f"Labels: {view.row['doc_type']} · {view.row['exam_type']} · {year}. "
        f"{len(view.chunks)} chunks on {view.page_count} pages."
    )
    return view


def _set(key: str, value) -> None:
    st.session_state[key] = value


def _choose_page(view: FileView) -> int:
    pages = list(range(1, view.page_count + 1))
    poor = view.poor_pages
    key = f"page:{view.drive_id}"  # each file remembers its own page
    if st.session_state.get(key) not in pages:
        st.session_state[key] = pages[0]

    def label(page: int) -> str:
        mark = "⚠ " if page in poor else ""
        return f"{mark}Page {page} ({len(view.chunks_on(page))} chunks)"

    page = st.selectbox("Page (⚠ poorly read)", pages, format_func=label, key=key)
    back, forward, skip = st.columns(3)
    back.button(
        "← Back page",
        on_click=_set,
        args=(key, page - 1),
        disabled=page == 1,
        width="stretch",
    )
    forward.button(
        "Next page →",
        on_click=_set,
        args=(key, page + 1),
        disabled=page == pages[-1],
        width="stretch",
    )
    skip.button(
        "Next poorly read page",
        on_click=_set,
        args=(key, page_tools.next_unfinished(poor, page)),
        disabled=not poor,
        width="stretch",
    )
    return page


def _page_chunks(view: FileView, page: int) -> None:
    st.subheader(f"Page {page} of {view.page_count}")
    flags = view.flags.get(page)
    if flags is None:
        st.caption("No record of how well this page was read.")
    elif not flags:
        st.success("This page was read well.")
    else:
        lines = "\n".join(f"- {FLAG_HELP.get(f, f)}" for f in flags)
        poor = any(f in POOR_FLAGS for f in flags)
        (st.warning if poor else st.info)(
            ("This page was poorly read:\n" if poor else "Note about this page:\n") + lines
        )

    on_page = view.chunks_on(page)
    if view.chunks and not on_page:
        st.info("No chunks from this page. A page without usable text has none.")
    for chunk in on_page:
        with st.container(border=True):
            st.markdown(
                f"**Chunk {chunk.position + 1} of {len(view.chunks)}** · "
                f"ID `{chunk.chunk_id[:8]}`"
            )
            # Document text is data: plain text only, so nothing in it is rendered.
            if chunk.heading:
                st.text(f"Heading: {chunk.heading}")
            st.text(chunk.text)


def _page_picture(view: FileView, page: int) -> None:
    path = page_tools.open_buttons(view.row["drive_link"], view.local_path)
    if not path:
        return
    image = page_tools.page_image(str(path), page, path.stat().st_mtime)
    if image:
        st.image(image, caption=f"Page {page}", width="stretch")
    else:
        st.info("No picture of this page. Open the file with a button above.")


def _guide() -> None:
    with st.expander("How to check chunks"):
        st.markdown(
            "- Each chunk is a piece of one page. PrepPath searches chunks and "
            "cites the page each one came from.\n"
            "- Compare the chunk text with the picture. Missing or jumbled text "
            "means answers from this page may be wrong.\n"
            "- **⚠ Poorly read** pages had no text, or text recognition probably "
            "failed. Their chunks are still searchable, so check them first.\n"
            "- To change what is used, change the approval on the review page and "
            "run the indexing again."
        )


main()
