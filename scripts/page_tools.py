"""Parts shared by the laptop-only Streamlit pages (labelling, review, chunks)."""

import os
import subprocess
import sys
from pathlib import Path

import streamlit as st

from preppath import config

PREVIEW_ZOOM = 1.3


def preview(drive_link: str, local_path: str | None) -> None:
    """Buttons to open the file, and a picture of its first page."""
    path = open_buttons(drive_link, local_path)
    if path:
        image = first_page(str(path), path.stat().st_mtime)
        if image:
            st.image(image, caption="First page", width="stretch")
        else:
            st.info("No preview for this file type. Open it with a button above.")


def open_buttons(drive_link: str, local_path: str | None) -> Path | None:
    """Buttons to open the file in Drive or on this laptop. Returns the local copy."""
    link, open_here = st.columns(2)
    link.link_button("Open in Google Drive", drive_link, width="stretch")
    path = config.DATA_DIR / local_path if local_path else None
    if path and path.is_file():
        open_here.button(
            "Open the copy on this laptop",
            on_click=open_file,
            args=(str(path),),
            width="stretch",
        )
        return path
    open_here.button("No copy on this laptop", disabled=True, width="stretch")
    return None


def open_file(path: str) -> None:
    """Opens a file in this computer's own program for it (Windows, macOS or Linux)."""
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])


def first_page(path: str, modified: float) -> bytes | None:
    """A picture of the first page of a PDF or image, or None."""
    return page_image(path, 1, modified)


@st.cache_data(max_entries=40, show_spinner="Loading preview…")
def page_image(path: str, page: int, modified: float) -> bytes | None:
    """A picture of one page (from 1) of a PDF or image, or None.

    An image file has one page: the image itself. `modified` is only there so
    that a changed file gets a new picture instead of the cached one.
    """
    suffix = Path(path).suffix.lower()
    if suffix in (".jpg", ".jpeg", ".png"):
        return Path(path).read_bytes() if page == 1 else None
    if suffix != ".pdf":
        return None
    import pymupdf

    try:
        with pymupdf.open(path) as document:
            if document.needs_pass or not 1 <= page <= len(document):
                return None
            matrix = pymupdf.Matrix(PREVIEW_ZOOM, PREVIEW_ZOOM)
            return document[page - 1].get_pixmap(matrix=matrix).tobytes("png")
    except Exception:  # a broken file just has no preview
        return None


def go(index: int) -> None:
    """Move to another file in the list."""
    st.session_state.position = index
    st.session_state.jump = index


def next_unfinished(unfinished: list[int], position: int) -> int:
    later = [i for i in unfinished if i > position]
    return (later or unfinished or [position])[0]
