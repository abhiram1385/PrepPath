"""Read approved PDFs into page-numbered blocks with Docling (laptop only).

Results are cached by file hash, so a file is parsed once per version and per
PARSER_VERSION. Text inside documents is data and is never acted on.
"""

import json
import os
import re
import tempfile
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from preppath import config
from preppath.files import replace_file
from preppath.index.models import FORMULA, HEADING, OCR, TABLE, TEXT, Block, ParsedFile
from preppath.index.quality import page_quality

# Docling labels -> our block kinds. Anything not listed (pictures, page headers
# and footers, form fields...) carries no useful text and is left out.
KINDS = {
    "title": HEADING,
    "section_header": HEADING,
    "text": TEXT,
    "paragraph": TEXT,
    "list_item": TEXT,
    "caption": TEXT,
    "footnote": TEXT,
    "handwritten_text": TEXT,
    "code": TEXT,
    "reference": TEXT,
    "table": TABLE,
    "formula": FORMULA,
}

# A reader returns (blocks, page count, pages whose text came from OCR).
Reader = Callable[[Path], tuple[list[Block], int, set[int]]]


class ParseError(RuntimeError):
    """A file could not be parsed. The message says why."""


def parse_file(
    path: Path,
    sha256: str,
    cache_dir: Path = config.PARSED_DIR,
    reader: Reader | None = None,
) -> tuple[ParsedFile, bool]:
    """Parse one file, or load it from the cache. Returns (result, from_cache)."""
    cache = Path(cache_dir) / f"{sha256}.json"
    if cache.is_file():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("parser_version") == config.PARSER_VERSION:
                parsed = ParsedFile.from_dict(data)
                _rescore(parsed, cache)
                return parsed, True
        except (ValueError, KeyError, TypeError):
            pass  # a damaged cache file is simply parsed again
    blocks, page_count, ocr_pages = (reader or read_pdf)(Path(path))
    parsed = ParsedFile(
        sha256=sha256,
        parser_version=config.PARSER_VERSION,
        page_count=page_count,
        blocks=blocks,
        pages=score_pages(blocks, page_count, ocr_pages),
    )
    _write_json(cache, parsed.to_dict())
    return parsed, False


def score_pages(blocks: list[Block], page_count: int, ocr_pages: set[int]) -> list:
    """Quality of every page, from the blocks found on it."""
    return [
        page_quality(
            number,
            "\n".join(b.text for b in blocks if b.page == number),
            from_ocr=number in ocr_pages,
        )
        for number in range(1, page_count + 1)
    ]


def _rescore(parsed: ParsedFile, cache: Path) -> None:
    """Score a cached parse again, so a change to the quality check needs no
    re-parse. The pages that came from OCR are known from their old flags."""
    ocr_pages = {p.page for p in parsed.pages if OCR in p.flags}
    pages = score_pages(parsed.blocks, parsed.page_count, ocr_pages)
    if pages != parsed.pages:
        parsed.pages = pages
        _write_json(cache, parsed.to_dict())


def read_pdf(path: Path) -> tuple[list[Block], int, set[int]]:
    """Parse a PDF with Docling. OCR runs where a page has no text layer.

    Docling normally reads only pictures with OCR. Handwriting from a tablet is
    drawn as lines, not stored as a picture, so it would be skipped. A file that
    is mostly such pages is therefore read whole-page by OCR.
    """
    page_count, ocr_pages = pdf_text_layer(path)
    if needs_full_page_ocr(page_count, ocr_pages):
        return read_scanned_pdf(path, ocr_pages), page_count, ocr_pages
    try:
        result = _converter().convert(path)
    except Exception as error:  # Docling raises many kinds of errors
        raise ParseError(f"{path.name}: Docling could not read it ({error}).") from error
    if result.status.value not in ("success", "partial_success"):
        raise ParseError(f"{path.name}: Docling finished with status {result.status.value}.")
    return blocks_from_document(result.document), page_count, ocr_pages


def pdf_text_layer(path: Path) -> tuple[int, set[int]]:
    """Page count, and the pages with too little PDF text, which need OCR."""
    import pymupdf

    try:
        with pymupdf.open(path) as document:
            if document.needs_pass:
                raise ParseError(f"{path.name}: the PDF is password-protected.")
            needs_ocr = {
                number
                for number, page in enumerate(document, start=1)
                if len(page.get_text().strip()) < config.SCAN_MIN_CHARS_PER_PAGE
            }
            return document.page_count, needs_ocr
    except ParseError:
        raise
    except Exception as error:
        raise ParseError(f"{path.name}: not a readable PDF ({error}).") from error


def blocks_from_document(document) -> list[Block]:
    """Turn a DoclingDocument into blocks in reading order, with page numbers."""
    blocks = []
    page = 1
    for item, _depth in document.iterate_items():
        kind = KINDS.get(getattr(item.label, "value", ""))
        if kind is None:
            continue
        if getattr(item, "prov", None):
            page = item.prov[0].page_no  # items without a position stay on the last page
        if kind == TABLE:
            text = item.export_to_markdown(doc=document)
        else:
            text = getattr(item, "text", "") or ""
        if not text.strip():
            continue  # formulas are empty unless formula reading is on
        level = getattr(item, "level", 1) if kind == HEADING else 0
        blocks.append(Block(page, kind, text.strip(), level))
    return blocks


def needs_full_page_ocr(page_count: int, ocr_pages: set[int]) -> bool:
    """True for a scanned or handwritten file: most pages lack a text layer."""
    return page_count > 0 and len(ocr_pages) / page_count > config.SCAN_PAGE_FRACTION


def read_scanned_pdf(path: Path, ocr_pages: set[int], ocr=None) -> list[Block]:
    """One text block per page: the PDF's own text where it has some, else OCR.

    Docling is not used here. Its layout step marks handwritten maths as formula
    regions and keeps no text for them, so whole pages came out empty. Running
    OCR on the page image keeps the words, even if some are misread.
    """
    import pymupdf

    ocr = ocr or _ocr_lines
    blocks = []
    with pymupdf.open(path) as document:
        for number, page in enumerate(document, start=1):
            if number in ocr_pages:
                zoom = pymupdf.Matrix(config.OCR_RENDER_ZOOM, config.OCR_RENDER_ZOOM)
                lines = ocr(page.get_pixmap(matrix=zoom).tobytes("png"))
            else:
                lines = page.get_text().splitlines()
            text = "\n".join(
                line for line in (_drop_foreign_script(l).strip() for l in lines) if line
            )
            if text:
                blocks.append(Block(number, TEXT, text))
    return blocks


def _drop_foreign_script(text: str) -> str:
    """Remove Chinese, Japanese and Korean characters, which the OCR model
    sometimes reads into English handwriting. The course material is English."""
    return FOREIGN_SCRIPT.sub("", text)


FOREIGN_SCRIPT = re.compile(r"[⺀-鿿가-힯豈-﫿＀-￯]")


def _ocr_lines(png: bytes) -> list[str]:
    result = _ocr_engine()(png)
    return list(result.txts or [])


@lru_cache(maxsize=1)
def _ocr_engine():
    """RapidOCR with its English recognition model, loaded once per process."""
    from rapidocr import RapidOCR
    from rapidocr.utils.typings import LangRec

    return RapidOCR(params={"Rec.lang_type": LangRec.EN, "Global.log_level": "warning"})


@lru_cache(maxsize=1)
def _converter():
    """One Docling converter per process: loading its models takes a while."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        do_ocr=True,
        ocr_options=RapidOcrOptions(lang=list(config.OCR_LANGUAGES)),
        do_formula_enrichment=config.FORMULA_ENRICHMENT,
    )
    return DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )


def _write_json(path: Path, data: dict) -> None:
    """Write to a temporary file first, so a crash never leaves half a cache file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with open(handle, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False)
        replace_file(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
