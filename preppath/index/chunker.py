"""Cut a parsed file into chunks that each belong to exactly one page.

Rules, in order:
1. A chunk never crosses a page, so every chunk can be cited by its page.
2. Slides: one chunk per slide (page), titled by the slide's heading.
3. Other files: a new chunk starts at each heading. The nearest headings, from
   this page or earlier ones, are kept as the chunk's heading path.
4. A piece longer than CHUNK_MAX_CHARS is cut at a paragraph, else a sentence,
   else a space. Text is never dropped.
5. A piece shorter than CHUNK_MIN_CHARS joins a neighbour on the same page,
   if the two together still fit.
"""

import hashlib
import re
import uuid
from dataclasses import dataclass

from preppath import config
from preppath.index.models import HEADING, Block, Chunk, ParsedFile

NAMESPACE = uuid.UUID("5d0c1c7e-6a52-4b1f-9a33-2f6f0e1d8b41")  # fixed for PrepPath
HEADING_PATH_CHARS = 200


@dataclass
class Source:
    """Who the chunks belong to and how the owner labelled the file."""

    course_code: str
    drive_id: str
    sha256: str
    path: str
    name: str
    doc_type: str
    exam_type: str
    year: str


@dataclass
class _Piece:
    page: int
    heading: str
    text: str


def chunk_file(parsed: ParsedFile, source: Source) -> list[Chunk]:
    """All chunks of one parsed file, in reading order."""
    pieces = []
    stack: list[tuple[int, str]] = []  # open headings as (level, text)
    for page in sorted({b.page for b in parsed.blocks}):
        blocks = [b for b in parsed.blocks if b.page == page]
        if source.doc_type == "slides":
            sections = _slide_section(page, blocks, stack)
        else:
            sections = _heading_sections(page, blocks, stack)
        for section in sections:
            pieces += [
                _Piece(page, section.heading, text)
                for text in split_text(section.text, config.CHUNK_MAX_CHARS)
            ]
    pieces = _join_small(pieces)

    flags = {p.page: p.flags for p in parsed.pages}
    return [
        Chunk(
            chunk_id=chunk_id(source, position, piece.text),
            course_code=source.course_code,
            drive_id=source.drive_id,
            sha256=source.sha256,
            path=source.path,
            name=source.name,
            page=piece.page,
            position=position,
            heading=piece.heading,
            text=piece.text,
            doc_type=source.doc_type,
            exam_type=source.exam_type,
            year=source.year,
            quality=list(flags.get(piece.page, [])),
        )
        for position, piece in enumerate(pieces)
    ]


def chunk_id(source: Source, position: int, text: str) -> str:
    """The same file version, chunking rules and text always give the same ID."""
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
    key = "|".join(
        (
            source.course_code,
            source.drive_id,
            source.sha256,
            str(config.CHUNKER_VERSION),
            str(position),
            digest,
        )
    )
    return str(uuid.uuid5(NAMESPACE, key))


def split_text(text: str, limit: int) -> list[str]:
    """Cut text into parts of at most `limit` characters at natural boundaries."""
    text = text.strip()
    parts = []
    while len(text) > limit:
        cut = _best_cut(text, limit)
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts


def _best_cut(text: str, limit: int) -> int:
    """Where to cut: the last paragraph, sentence or space end before the limit."""
    window = text[: limit + 1]
    for pattern in (r"\n\s*\n", r"\n", r"[.!?](?=\s)", r"\s"):
        ends = [m.end() for m in re.finditer(pattern, window)]
        # Cutting very early would leave a tiny piece; prefer the next boundary kind.
        ends = [e for e in ends if e >= limit // 3]
        if ends:
            return ends[-1]
    return limit  # one very long word: cut it


@dataclass
class _Section:
    heading: str
    text: str


def _slide_section(
    page: int, blocks: list[Block], stack: list[tuple[int, str]]
) -> list[_Section]:
    """A whole slide is one section; its first heading becomes its title."""
    title = next((b.text.strip() for b in blocks if b.kind == HEADING), "")
    body = [b.text.strip() for b in blocks if b.text.strip()]
    if title:
        body.remove(title)  # the title is the heading, not repeated in the text
        stack[:] = [(1, title)]
    if not body:
        return [_Section("", title)] if title else []
    return [_Section(_path(stack), "\n".join(body))]


def _heading_sections(
    page: int, blocks: list[Block], stack: list[tuple[int, str]]
) -> list[_Section]:
    """Sections of one page, each starting at a heading. Headings carry over pages."""
    sections: list[_Section] = []
    current: list[str] = []

    def close():
        if current:
            sections.append(_Section(_path(stack), "\n".join(current)))
            current.clear()

    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        if block.kind == HEADING:
            close()
            level = max(block.level, 1)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text))
        else:
            current.append(text)
    close()
    return sections


def _path(stack: list[tuple[int, str]]) -> str:
    path = " > ".join(text for _, text in stack)
    if len(path) > HEADING_PATH_CHARS:
        path = "…" + path[-(HEADING_PATH_CHARS - 1) :]
    return path


def _join_small(pieces: list[_Piece]) -> list[_Piece]:
    """Join short pieces to a neighbour on the same page, if the result still fits."""
    joined: list[_Piece] = []
    for piece in pieces:
        last = joined[-1] if joined else None
        small = len(piece.text) < config.CHUNK_MIN_CHARS or (
            last is not None and len(last.text) < config.CHUNK_MIN_CHARS
        )
        if last and small and last.page == piece.page:
            text = _combine(last, piece)
            if len(text) <= config.CHUNK_MAX_CHARS:
                last.text = text
                continue
        joined.append(piece)
    return joined


def _combine(first: _Piece, second: _Piece) -> str:
    """Keep the second piece's heading visible when two sections are joined."""
    if second.heading and second.heading != first.heading:
        title = second.heading.split(" > ")[-1]
        return f"{first.text}\n{title}\n{second.text}"
    return f"{first.text}\n{second.text}"
