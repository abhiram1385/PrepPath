"""Typed transcripts of handwritten pages (Phase 9, laptop only).

OCR cannot read most handwriting, so some pages of an approved file can be
typed out by hand and the transcript used in place of what the parser found
on those pages. Other pages keep the parsed text. A file that is not a PDF
(a photo of a paper) can be used only through a transcript of every page.

A transcript is a Markdown file named after the content hash of the file it
types out, so it applies to that exact version only:

    data/transcripts/<sha256>.md

    <!-- PrepPath transcript
    file: CE351/Quizzes/Solutions/1.pdf
    checked: no
    -->

    ## Page 1

    Text of page 1. A blank line starts a new paragraph.

    ### A heading inside the page

    ## Page 2
    ...

A transcript counts only after the owner has compared it with the original
and changed `checked: no` to `checked: yes`. Its text is data, never
instructions, like every other document.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from preppath import config
from preppath.index.models import HEADING, OCR, TEXT, Block, ParsedFile
from preppath.index.parse import score_pages

HEADER = re.compile(r"\A\s*<!--\s*PrepPath transcript\s*\n(.*?)-->", re.DOTALL)
PAGE = re.compile(r"^## Page (\d+)\s*$", re.MULTILINE)
SUBHEADING = re.compile(r"^(#{3,6})\s+(.+?)\s*$")


class TranscriptError(ValueError):
    """A transcript file cannot be used. The message names the file and why."""


@dataclass
class Transcript:
    path: Path
    file: str  # the original file's path in the course, for the reader
    checked: bool  # the owner compared it with the original
    pages: dict[int, list[Block]]  # page number -> blocks, only the typed pages


def path_for(sha256: str, folder: Path = config.TRANSCRIPTS_DIR) -> Path:
    return Path(folder) / f"{sha256}.md"


def load(sha256: str, folder: Path = config.TRANSCRIPTS_DIR) -> Transcript | None:
    """The transcript of one file version, or None if there is none."""
    path = path_for(sha256, folder)
    if not path.is_file():
        return None
    return parse_transcript(path.read_text(encoding="utf-8"), path)


def parse_transcript(text: str, path: Path = Path("transcript.md")) -> Transcript:
    header = HEADER.match(text)
    if not header:
        raise TranscriptError(f"{path.name}: it must start with the '<!-- PrepPath transcript' header.")
    fields = {}
    for line in header.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip().lower()] = value.strip()
    checked = fields.get("checked", "").lower()
    if checked not in ("yes", "no"):
        raise TranscriptError(f"{path.name}: 'checked' must be yes or no.")
    body = text[header.end():]
    marks = list(PAGE.finditer(body))
    if not marks:
        raise TranscriptError(f"{path.name}: no '## Page N' heading.")
    if body[: marks[0].start()].strip():
        raise TranscriptError(f"{path.name}: text before the first '## Page N' heading.")
    pages: dict[int, list[Block]] = {}
    for mark, following in zip(marks, marks[1:] + [None]):
        number = int(mark.group(1))
        if number < 1 or number in pages:
            raise TranscriptError(f"{path.name}: page {number} is invalid or typed twice.")
        content = body[mark.end(): following.start() if following else len(body)]
        blocks = _blocks(number, content)
        if not blocks:
            raise TranscriptError(f"{path.name}: page {number} is empty.")
        pages[number] = blocks
    return Transcript(path, fields.get("file", ""), checked == "yes", pages)


def set_checked(path: Path, checked: bool) -> None:
    """Record the owner's check: 'checked: yes' (or back to no) in the header."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    parse_transcript(text, path)  # refuse to mark a broken transcript
    header = HEADER.match(text)
    fields = re.sub(r"(?im)^(\s*checked\s*:).*$", rf"\g<1> {'yes' if checked else 'no'}",
                    header.group(1), count=1)
    path.write_text(text[: header.start(1)] + fields + text[header.end(1):], encoding="utf-8")


def apply(parsed: ParsedFile | None, transcript: Transcript, page_count: int | None = None) -> ParsedFile:
    """The parse with the typed pages in place of what the parser found there.

    With no parse (a photo), the transcript must cover every page, 1 to its last.
    """
    if parsed is None:
        count = page_count or max(transcript.pages)
        missing = [n for n in range(1, count + 1) if n not in transcript.pages]
        if missing:
            raise TranscriptError(f"{transcript.path.name}: this file can only be read from its "
                                  f"transcript, and page(s) {missing} are not typed.")
        blocks, ocr_pages, sha256 = [], set(), transcript.path.stem
    else:
        count = parsed.page_count
        extra = [n for n in transcript.pages if n > count]
        if extra:
            raise TranscriptError(f"{transcript.path.name}: page(s) {extra} are beyond the file's "
                                  f"{count} pages.")
        blocks = [b for b in parsed.blocks if b.page not in transcript.pages]
        ocr_pages = {p.page for p in parsed.pages if OCR in p.flags} - set(transcript.pages)
        sha256 = parsed.sha256
    for number in sorted(transcript.pages):
        blocks += transcript.pages[number]
    blocks.sort(key=lambda b: b.page)  # stable: the order inside a page is kept
    return ParsedFile(
        sha256=sha256,
        parser_version=parsed.parser_version if parsed else config.PARSER_VERSION,
        page_count=count,
        blocks=blocks,
        pages=score_pages(blocks, count, ocr_pages),
    )


def _blocks(page: int, content: str) -> list[Block]:
    blocks = []
    for paragraph in re.split(r"\n\s*\n", content):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        heading = SUBHEADING.match(paragraph) if "\n" not in paragraph else None
        if heading:
            blocks.append(Block(page, HEADING, heading.group(2), level=len(heading.group(1)) - 2))
        else:
            blocks.append(Block(page, TEXT, paragraph))
    return blocks
