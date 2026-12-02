"""Quick text reading for the ingestion checks (not the Phase 2 parser)."""

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from preppath import config

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".heic"}
ARCHIVE_SUFFIXES = {".zip", ".rar", ".7z", ".tar", ".gz"}
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".tex", ".py", ".m"}
CACHE_VERSION = 2  # raise this when extraction changes, to discard old results


@dataclass
class ExtractedText:
    kind: str  # "pdf", "docx", "pptx", "text", "image", "archive" or "unsupported"
    readable: bool
    pages: list[str] = field(default_factory=list)  # pages, slides or one block
    page_count: int | None = None
    is_scan: bool = False
    has_scanned_pages: bool = False  # some pages are images with little text
    error: str = ""

    def first_pages(self, count: int) -> str:
        return "\n".join(self.pages[:count])


def extract_text(path: Path) -> ExtractedText:
    """Read what text a file has. Broken files are reported, not raised."""
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return ExtractedText(
            "image", True, page_count=1, is_scan=True, has_scanned_pages=True
        )
    if suffix in ARCHIVE_SUFFIXES:
        return ExtractedText("archive", False, error="archive not opened")
    readers = {".pdf": _read_pdf, ".docx": _read_docx, ".pptx": _read_pptx}
    reader = readers.get(suffix) or (_read_plain if suffix in TEXT_SUFFIXES else None)
    if reader is None:
        return ExtractedText("unsupported", False, error=f"unsupported type {suffix!r}")
    try:
        return reader(path)
    except Exception as error:  # the libraries raise many unrelated error types
        return ExtractedText(
            suffix.lstrip("."), False, error=f"{type(error).__name__}: {error}"
        )


def load_text(path: Path, sha256: str, cache_dir: Path) -> ExtractedText:
    """extract_text, remembering the result for each file content."""
    cache = cache_dir / f"{sha256}{path.suffix.lower()}.v{CACHE_VERSION}.json"
    if cache.exists():
        try:
            return ExtractedText(**json.loads(cache.read_text(encoding="utf-8")))
        except (ValueError, TypeError):
            pass  # damaged cache entry: read the file again
    result = extract_text(path)
    if not result.readable:
        return result  # a failure may be temporary, so it is tried again next time
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(asdict(result)), encoding="utf-8")
    return result


def _read_pdf(path: Path) -> ExtractedText:
    import pymupdf

    with pymupdf.open(path) as document:
        if document.needs_pass:
            return ExtractedText("pdf", False, error="password protected")
        pages, scanned = [], 0
        for page in document:
            text = page.get_text()
            # Comments and filled-in form fields can hold names too.
            extras = [a.info.get("content", "") for a in page.annots()]
            extras += [str(w.field_value or "") for w in page.widgets()]
            pages.append(_clean("\n".join([text, *filter(None, extras)])))
            if len(text.strip()) < config.SCAN_MIN_CHARS_PER_PAGE and _is_picture(page):
                scanned += 1
    if not pages:
        return ExtractedText("pdf", False, error="no pages")
    return ExtractedText(
        "pdf",
        True,
        pages,
        page_count=len(pages),
        is_scan=scanned / len(pages) > config.SCAN_PAGE_FRACTION,
        has_scanned_pages=scanned > 0,
    )


def _is_picture(page) -> bool:
    """True for a page made of images or of many drawn lines."""
    return bool(page.get_images()) or (
        len(page.get_drawings()) >= config.SCAN_MIN_DRAWINGS
    )


def _read_docx(path: Path) -> ExtractedText:
    import docx

    document = docx.Document(str(path))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        parts += [cell.text for row in table.rows for cell in row.cells]
    for section in document.sections:
        parts += [p.text for p in section.header.paragraphs]
        parts += [p.text for p in section.footer.paragraphs]
    text = _clean("\n".join(parts))
    has_images = len(document.inline_shapes) > 0
    image_only = has_images and len(text.strip()) < config.SCAN_MIN_CHARS_PER_PAGE
    return ExtractedText(
        "docx", True, [text], is_scan=image_only, has_scanned_pages=image_only
    )


def _read_pptx(path: Path) -> ExtractedText:
    import pptx
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    slides, scanned = [], 0
    for slide in pptx.Presentation(str(path)).slides:
        parts, has_picture = [], False
        for shape in _all_shapes(slide.shapes):
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            elif getattr(shape, "has_table", False) and shape.has_table:
                parts += [c.text for row in shape.table.rows for c in row.cells]
            elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                has_picture = True
        on_slide = _clean("\n".join(parts))
        notes = ""
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = _clean(slide.notes_slide.notes_text_frame.text)
        slides.append("\n".join(filter(None, [on_slide, notes])))
        if has_picture and not on_slide.strip():
            scanned += 1
    if not slides:
        return ExtractedText("pptx", False, error="no slides")
    return ExtractedText(
        "pptx",
        True,
        slides,
        page_count=len(slides),
        is_scan=scanned / len(slides) > config.SCAN_PAGE_FRACTION,
        has_scanned_pages=scanned > 0,
    )


def _all_shapes(shapes):
    """Every shape on a slide, including those inside groups."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _all_shapes(shape.shapes)
        else:
            yield shape


def _read_plain(path: Path) -> ExtractedText:
    text = path.read_text(encoding="utf-8", errors="replace")
    return ExtractedText("text", True, [_clean(text)])


def _clean(text: str) -> str:
    """Drop characters that cannot be stored, such as unpaired surrogates."""
    return text.encode("utf-8", errors="replace").decode("utf-8").replace("\x00", "")
