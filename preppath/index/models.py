"""Shared records for parsing, chunking and indexing (Phase 2).

    parse.py        approved PDF -> ParsedFile (blocks with page numbers), cached
    quality.py      page text -> PageQuality
    chunker.py      ParsedFile -> list[Chunk], each chunk on exactly one page
    chunk_store.py  chunks in SQLite, for inspection
    embed.py        chunk text -> dense and sparse vectors
    vector_index.py chunks -> Qdrant points (no duplicates, stale points removed)

Text inside documents is data. Nothing here acts on what a document says.
"""

from dataclasses import asdict, dataclass, field

# Block kinds. Pictures, page headers and footers are not kept as blocks.
HEADING = "heading"
TEXT = "text"
TABLE = "table"  # text is the table as Markdown
FORMULA = "formula"  # only kept when formula reading produced text
BLOCK_KINDS = (HEADING, TEXT, TABLE, FORMULA)

# Page quality flags. Only EMPTY and GARBLED make a page poor.
OCR = "ocr"  # the page had no usable text layer, so its text came from OCR
EMPTY = "empty"  # no text at all
LITTLE_TEXT = "little_text"  # some text, below config.QUALITY_MIN_CHARS
GARBLED = "garbled"  # too few real-looking words, or odd characters
POOR_FLAGS = (EMPTY, GARBLED)


@dataclass(frozen=True)
class Block:
    """A piece of a parsed file, in reading order."""

    page: int  # from 1
    kind: str  # one of BLOCK_KINDS
    text: str
    level: int = 0  # heading level (1 = top); 0 for anything else


@dataclass
class PageQuality:
    page: int  # from 1
    chars: int  # characters of text found on the page
    word_share: float  # share of tokens that look like words, numbers or maths
    odd_share: float  # share of characters outside normal text and maths
    flags: list[str] = field(default_factory=list)

    @property
    def poor(self) -> bool:
        return any(flag in POOR_FLAGS for flag in self.flags)


@dataclass
class ParsedFile:
    """The parse of one file version. Cached as JSON under its content hash."""

    sha256: str
    parser_version: int  # config.PARSER_VERSION when it was parsed
    page_count: int
    blocks: list[Block]
    pages: list[PageQuality]  # one per page, in page order

    def poor_pages(self) -> list[int]:
        return [page.page for page in self.pages if page.poor]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ParsedFile":
        return cls(
            sha256=data["sha256"],
            parser_version=data["parser_version"],
            page_count=data["page_count"],
            blocks=[Block(**block) for block in data["blocks"]],
            pages=[PageQuality(**page) for page in data["pages"]],
        )


@dataclass
class Chunk:
    """A searchable piece of one page. A chunk never spans two pages."""

    chunk_id: str  # from chunker.chunk_id(); also the Qdrant point ID
    course_code: str
    drive_id: str
    sha256: str
    path: str  # path inside Drive
    name: str
    page: int  # from 1
    position: int  # order of the chunk within its file, from 0
    heading: str  # heading path, nearest last ("" if none)
    text: str
    doc_type: str  # the owner's labels from the review CSV
    exam_type: str
    year: str  # "" when unknown
    quality: list[str] = field(default_factory=list)  # flags of the chunk's page

    def embedding_text(self) -> str:
        """What the embedding models read: the heading gives the text context."""
        return f"{self.heading}\n{self.text}" if self.heading else self.text

    def payload(self) -> dict:
        """Everything except the ID, which is stored separately."""
        data = asdict(self)
        data.pop("chunk_id")
        return data
