"""Phase 2 in order: approved files -> parse -> chunk -> save -> index.

Only files approved in the review CSV are used, and only if the copy on this
laptop still has the content that was approved. Labels come from the review
CSV, so the owner's corrections are what the index stores.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from preppath import config
from preppath.index import chunker, parse, transcript, vector_index
from preppath.index.chunk_store import ChunkStore
from preppath.index.models import Chunk, ParsedFile
from preppath.ingest import review
from preppath.ingest.models import DOWNLOADED
from preppath.ingest.pipeline import CourseFiles
from preppath.ingest.store import Store


@dataclass
class FileResult:
    path: str
    pages: int = 0
    poor_pages: list[int] = field(default_factory=list)
    chunks: int = 0
    from_cache: bool = False
    skipped: str = ""  # why the file was left out, if it was
    typed_pages: list[int] = field(default_factory=list)  # pages read from a checked transcript
    transcript: str = ""  # a transcript that was not used, and why


@dataclass
class IndexSummary:
    course_code: str
    files: list[FileResult] = field(default_factory=list)
    collection: str = ""
    sync: vector_index.SyncResult | None = None

    @property
    def used(self) -> list[FileResult]:
        return [f for f in self.files if not f.skipped]

    @property
    def skipped(self) -> list[FileResult]:
        return [f for f in self.files if f.skipped]


def build_chunks(
    store: Store,
    course_code: str,
    files: CourseFiles,
    cache_dir: Path | None = None,
    reader: parse.Reader | None = None,
    progress: Callable[[int, int, FileResult], None] | None = None,
) -> tuple[list[Chunk], IndexSummary]:
    """Parse and chunk every approved file. Nothing is indexed here.

    progress(number, total, result) is called after each file, if given.
    """
    cache_dir = cache_dir or files.data_dir / config.PARSED_DIR.name
    summary = IndexSummary(course_code)
    approved = review.approved_documents(files.review_csv)
    rows = review.load_review(files.review_csv)
    analyses = store.analyses(course_code)
    documents = {d.drive_id: d for d in store.documents(course_code)}

    chunks: list[Chunk] = []
    ordered = sorted(approved.items(), key=lambda i: rows[i[0]]["path"])
    for number, (drive_id, sha256) in enumerate(ordered, start=1):
        row = rows[drive_id]
        result = FileResult(row["path"])
        summary.files.append(result)
        chunks += _file_chunks(
            course_code, drive_id, sha256, row, result,
            documents, analyses, files, cache_dir, reader,
        )
        if progress:
            progress(number, len(ordered), result)
    return chunks, summary


def _file_chunks(
    course_code, drive_id, sha256, row, result, documents, analyses, files, cache_dir, reader
) -> list[Chunk]:
    """The chunks of one approved file, or [] with the reason in result.skipped."""
    document = documents.get(drive_id)
    local = files.data_dir / document.local_path if document and document.local_path else None
    analysis = analyses.get(drive_id)
    if not document or document.status != DOWNLOADED or not local or not local.is_file():
        result.skipped = "no copy on this laptop"
    elif _sha256(local) != sha256:
        result.skipped = "content changed since it was approved; review it again"
    elif analysis and analysis.duplicate_of:
        result.skipped = "exact copy of another file"
    if result.skipped:
        return []
    try:
        typed = transcript.load(sha256, files.data_dir / config.TRANSCRIPTS_DIR.name)
    except transcript.TranscriptError as error:
        typed, result.transcript = None, f"not used: {error}"
    if typed and not typed.checked:
        typed, result.transcript = None, "not used yet: the owner has not checked it (checked: no)"
    is_pdf = local.suffix.lower() == ".pdf"
    if not is_pdf and not typed:
        result.skipped = "only PDFs are parsed so far (a checked transcript would make it usable)"
        return []
    try:
        parsed = None
        if is_pdf:
            parsed, result.from_cache = parse.parse_file(local, sha256, cache_dir, reader)
        if typed:
            parsed = transcript.apply(parsed, typed)
            result.typed_pages = sorted(typed.pages)
    except parse.ParseError as error:
        result.skipped = f"could not be parsed: {error}"
        return []
    except transcript.TranscriptError as error:
        result.skipped = f"transcript cannot be used: {error}"
        return []
    source = chunker.Source(
        course_code=course_code,
        drive_id=drive_id,
        sha256=sha256,
        path=row["path"],
        name=row["name"],
        doc_type=row["doc_type"],
        exam_type=row["exam_type"],
        year=row["year"],
    )
    file_chunks = chunker.chunk_file(parsed, source)
    result.pages, result.chunks = parsed.page_count, len(file_chunks)
    result.poor_pages = parsed.poor_pages()
    return file_chunks


def run(
    store: Store,
    course_code: str,
    files: CourseFiles,
    embedder=None,
    client=None,
    cache_dir: Path | None = None,
    reader: parse.Reader | None = None,
    progress: Callable[[int, int, FileResult], None] | None = None,
) -> IndexSummary:
    """Parse, chunk, save the chunks, and (if an embedder is given) sync the index."""
    chunks, summary = build_chunks(store, course_code, files, cache_dir, reader, progress)
    with ChunkStore(files.database) as chunk_store:
        chunk_store.replace_course(course_code, chunks)
    if embedder is not None:
        own_client = client is None
        client = client or vector_index.open_local(files.data_dir / config.QDRANT_LOCAL_DIR.name)
        try:
            summary.collection = vector_index.collection_name(
                embedder.dense_model, embedder.sparse_model
            )
            summary.sync = vector_index.sync_course(
                client, summary.collection, course_code, chunks, embedder
            )
        finally:
            if own_client:
                client.close()
    _write_report(files.data_dir / "reports" / f"{course_code}_index.md", summary)
    return summary


def load_parsed(sha256: str, cache_dir: Path = config.PARSED_DIR) -> ParsedFile | None:
    """The cached parse of a file version, for the inspection page."""
    path = Path(cache_dir) / f"{sha256}.json"
    if not path.is_file():
        return None
    return ParsedFile.from_dict(json.loads(path.read_text(encoding="utf-8")))


def format_report(summary: IndexSummary) -> str:
    used = summary.used
    pages = sum(f.pages for f in used)
    poor = sum(len(f.poor_pages) for f in used)
    lines = [
        f"# Index report: {summary.course_code}",
        "",
        f"- Files used: {len(used)} (skipped: {len(summary.skipped)})",
        f"- Pages: {pages}, poorly read: {poor}",
        f"- Chunks: {sum(f.chunks for f in used)}",
    ]
    if summary.sync:
        s = summary.sync
        lines.append(
            f"- Index `{summary.collection}`: {s.added} added, {s.removed} removed, "
            f"{s.kept} unchanged"
        )
    lines += ["", "| File | Pages | Poorly read pages | Chunks |", "|---|---|---|---|"]
    for f in used:
        poor_pages = ", ".join(map(str, f.poor_pages)) or "-"
        lines.append(f"| {f.path} | {f.pages} | {poor_pages} | {f.chunks} |")
    typed = [f for f in used if f.typed_pages or f.transcript]
    if typed:
        lines += ["", "## Transcripts", ""]
        lines += [f"- {f.path}: " + (f"pages {', '.join(map(str, f.typed_pages))} typed by hand"
                                     if f.typed_pages else f"transcript {f.transcript}") for f in typed]
    if summary.skipped:
        lines += ["", "## Skipped", ""]
        lines += [f"- {f.path}: {f.skipped}" for f in summary.skipped]
    return "\n".join(lines) + "\n"


def _write_report(path: Path, summary: IndexSummary) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(format_report(summary), encoding="utf-8")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
