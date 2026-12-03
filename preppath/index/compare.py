"""Compare embedding models on the owner's question set (Phase 2, step 8).

The owner writes questions whose answer is on a known page of a known file.
Every candidate model indexes the course's chunks into its own collection in a
separate local Qdrant folder (config.EVAL_QDRANT_DIR, never the real index),
answers each question, and is scored:

    correct hit  a chunk from the question's file, on one of its pages
    recall@k     share of questions with a correct hit in the top k
    MRR          mean of 1 / (rank of the first correct hit), 0 if none in the top k

Configurations: each dense candidate alone, each sparse candidate alone, and
each dense candidate fused with the current sparse model by our own rrf().

Models are loaded through functions passed in, so tests use small fakes and no
model is ever downloaded in a test.
"""

import csv
import gc
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from qdrant_client import QdrantClient, models

from preppath import config
from preppath.index import vector_index
from preppath.index.fusion import rrf
from preppath.index.models import Chunk
from preppath.ingest.pipeline import CourseFiles

COLUMNS = ("question", "file", "pages", "source", "notes")
# Optional: other places that answer the question equally well, such as the
# same topic in another year's slides: "path @ 3;4 | other path @ 7".
ALSO = "also"
# Optional: the owner's check (preppath/chat/question_check.py); "drop" leaves the row out.
CHECK, DROP = "check", "drop"
ALSO_SEPARATOR, AT = "|", "@"
SOURCES = ("paper", "own")  # from a quiz or exam paper, or in the owner's words
EXAMPLE_MARK = "EXAMPLE"  # notes of the template's invented rows start with this

DENSE, SPARSE, HYBRID = "dense", "sparse", "hybrid"
KINDS = (DENSE, SPARSE, HYBRID)

# Invented rows, so the owner sees the format. They are refused if left in.
TEMPLATE_ROWS = (
    {
        "question": "What does Horton's equation describe?",
        "file": "Example folder/Lecture 4 Infiltration.pdf",
        "pages": "12",
        "source": "own",
        "notes": f"{EXAMPLE_MARK}: invented row, delete it before running",
    },
    {
        "question": "Define the unit hydrograph and state its assumptions.",
        "file": "Example folder/Endsem 2021 solutions.pdf",
        "pages": "3;4",
        "source": "paper",
        "notes": f"{EXAMPLE_MARK}: invented row, delete it before running",
    },
)


class QuestionFileError(ValueError):
    """The question CSV is missing or has a bad row."""


@dataclass(frozen=True)
class Question:
    row: int  # row in the spreadsheet; the header is row 1
    text: str
    file: str  # Drive path, as in the review CSV's path column
    pages: tuple[int, ...]
    source: str
    notes: str = ""
    also: tuple[tuple[str, tuple[int, ...]], ...] = ()  # other (file, pages)

    @property
    def answers(self) -> tuple[tuple[str, tuple[int, ...]], ...]:
        """Every (file, pages) that counts as a correct place."""
        return ((self.file, self.pages), *self.also)


@dataclass
class Result:
    """One configuration's figures, or why it failed."""

    kind: str  # DENSE, SPARSE or HYBRID
    model: str  # for HYBRID: "dense + sparse"
    current: bool = False  # the models the index uses now
    recall: float | None = None
    mrr: float | None = None
    index_seconds: float | None = None
    query_ms: float | None = None  # mean per question, embedding included
    memory_mb: float | None = None
    error: str = ""

    @property
    def failed(self) -> bool:
        return bool(self.error)


@dataclass
class Comparison:
    course_code: str
    chunks: int
    questions: list[Question]  # the ones scored
    skipped: list[tuple[Question, str]] = field(default_factory=list)
    results: list[Result] = field(default_factory=list)
    missed_by_all: list[Question] = field(default_factory=list)
    limit: int = config.SEARCH_LIMIT
    prefetch: int = config.FUSION_PREFETCH
    hybrid_sparse: str = config.SPARSE_MODEL


# ---------------------------------------------------------------- file paths


def questions_path(files: CourseFiles) -> Path:
    return files.data_dir / config.EVAL_DIR.name / f"{files.course_code}_questions.csv"


def eval_qdrant_dir(files: CourseFiles) -> Path:
    return files.data_dir / config.EVAL_DIR.name / config.EVAL_QDRANT_DIR.name


def report_path(files: CourseFiles) -> Path:
    return files.data_dir / config.REPORTS_DIR.name / f"{files.course_code}_model_comparison.md"


# ------------------------------------------------------------- question file


def write_template(path: Path) -> bool:
    """Write the header and two invented rows. An existing file is never touched.

    Returns False when the file already exists.
    """
    path = Path(path)
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    # "x" mode fails rather than overwrite, even if the file appeared just now.
    # utf-8-sig writes a BOM, so Excel reads the file as UTF-8.
    with open(path, "x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=(*COLUMNS, ALSO), restval="")
        writer.writeheader()
        writer.writerows(TEMPLATE_ROWS)
    return True


def load_questions(path: Path) -> list[Question]:
    """Read and check the question CSV. A bad row stops loading and is named."""
    path = Path(path)
    if not path.is_file():
        raise QuestionFileError(f"No question file at {path}.")
    try:
        with open(path, encoding="utf-8-sig", newline="") as file:
            rows = list(csv.reader(file))
    except UnicodeDecodeError:
        raise QuestionFileError(
            f"{path} is not UTF-8. In Excel, save it as 'CSV UTF-8 (Comma delimited)'."
        ) from None

    if not rows:
        raise QuestionFileError(f"{path} is empty; it needs the header row.")
    header = [name.strip().lower() for name in rows[0]]
    missing = [name for name in COLUMNS if name not in header]
    if missing:
        raise QuestionFileError(f"{path}: missing column(s): {', '.join(missing)}.")
    position = {name: header.index(name) for name in COLUMNS}
    for optional in (ALSO, CHECK):
        if optional in header:
            position[optional] = header.index(optional)

    questions = []
    for number, values in enumerate(rows[1:], start=2):
        if not any(value.strip() for value in values):
            continue  # Excel often leaves blank rows at the end
        cell = {
            name: values[index].strip() if index < len(values) else ""
            for name, index in position.items()
        }
        cell.setdefault(ALSO, "")
        if cell.get(CHECK, "").lower() == DROP:
            continue  # the owner left this question out
        questions.append(_question(number, cell, path))
    if not questions:
        raise QuestionFileError(f"{path} has no questions yet.")
    return questions


def _question(number: int, cell: dict[str, str], path: Path) -> Question:
    def bad(problem: str) -> QuestionFileError:
        return QuestionFileError(f"{path.name}, row {number}: {problem}")

    if cell["notes"].upper().startswith(EXAMPLE_MARK):
        raise bad("this is an invented example row from the template; delete it.")
    if not cell["question"]:
        raise bad("the question is empty.")
    if not cell["file"]:
        raise bad("the file is empty; copy the path column of the review CSV.")
    pages = parse_pages(cell["pages"], bad)
    source = cell["source"].lower()
    if source not in SOURCES:
        raise bad(f"source must be {' or '.join(SOURCES)}, not {cell['source']!r}.")
    return Question(number, cell["question"], cell["file"], pages, source,
                    cell["notes"], parse_also(cell[ALSO], bad))


def parse_also(text: str, bad) -> tuple[tuple[str, tuple[int, ...]], ...]:
    """"path @ 3;4 | other path @ 7" -> ((path, (3, 4)), (other path, (7,)))."""
    also = []
    for part in text.split(ALSO_SEPARATOR):
        if not part.strip():
            continue
        file, at, page_text = part.rpartition(AT)
        if not at or not file.strip():
            raise bad(f"'also' entry {part.strip()!r} needs the form: path @ pages.")
        also.append((file.strip(), parse_pages(page_text, bad)))
    return tuple(also)


def parse_pages(text: str, bad) -> tuple[int, ...]:
    """"3; 4" -> (3, 4). bad(message) makes the exception to raise."""
    pages = []
    for part in text.split(";"):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit() or int(part) < 1:
            raise bad(f"page {part!r} is not a page number (use e.g. 3 or 3;4).")
        pages.append(int(part))
    if not pages:
        raise bad("no page given (use e.g. 3 or 3;4).")
    return tuple(sorted(set(pages)))


# ------------------------------------------------------------------- scoring


def is_correct(chunk: Chunk, question: Question) -> bool:
    return any(chunk.path == file and chunk.page in pages for file, pages in question.answers)


def first_correct_rank(
    ranking: list[str], question: Question, chunks: dict[str, Chunk], limit: int
) -> int | None:
    """Rank (from 1) of the first correct chunk in the top `limit`, or None."""
    for rank, chunk_id in enumerate(ranking[:limit], start=1):
        chunk = chunks.get(chunk_id)
        if chunk is not None and is_correct(chunk, question):
            return rank
    return None


def score(
    rankings: list[list[str]], questions: list[Question], chunks: dict[str, Chunk], limit: int
) -> tuple[float, float]:
    """(recall@limit, MRR@limit) over the questions; rankings[i] answers questions[i]."""
    ranks = [first_correct_rank(r, q, chunks, limit) for r, q in zip(rankings, questions)]
    recall = sum(rank is not None for rank in ranks) / len(questions)
    mrr = sum(1 / rank for rank in ranks if rank is not None) / len(questions)
    return recall, mrr


def check_questions(
    questions: list[Question], chunks: list[Chunk]
) -> tuple[list[Question], list[tuple[Question, str]]]:
    """Split questions into those that can be answered and those that cannot.

    A question whose file or pages have no chunk cannot be found by any model
    (wrong path, unapproved file, or an empty page), so it is left out of the
    scores and listed instead.
    """
    pages_by_file: dict[str, set[int]] = {}
    for chunk in chunks:
        pages_by_file.setdefault(chunk.path, set()).add(chunk.page)
    usable, skipped = [], []
    for question in questions:
        # Every listed place must exist, so a typo in an 'also' entry is caught.
        problem = None
        for file, wanted in question.answers:
            pages = pages_by_file.get(file)
            if pages is None:
                problem = f"no chunks from {file} (check the path)"
            elif not pages.intersection(wanted):
                problem = f"no chunks on {file} pages {';'.join(map(str, wanted))}"
            if problem:
                break
        if problem:
            skipped.append((question, problem))
        else:
            usable.append(question)
    return usable, skipped


# ------------------------------------------------------------- the comparison


@dataclass
class _Run:
    """What one model produced: its result and, if it worked, its rankings."""

    result: Result
    rankings: list[list[str]] | None = None


def compare(
    course_code: str,
    chunks: list[Chunk],
    questions: list[Question],
    client: QdrantClient,
    load_dense: Callable[[str], object],
    load_sparse: Callable[[str], object],
    dense_models: tuple[str, ...] = config.DENSE_CANDIDATES,
    sparse_models: tuple[str, ...] = config.SPARSE_CANDIDATES,
    hybrid_sparse: str = config.SPARSE_MODEL,
    limit: int = config.SEARCH_LIMIT,
    prefetch: int = config.FUSION_PREFETCH,
    rss: Callable[[], int] | None = None,
    progress: Callable[[str], None] | None = None,
) -> Comparison:
    """Index, search and score every configuration. A failing model is reported.

    load_dense(name) returns an object with dense(texts), dense_query(text) and
    dense_size; load_sparse(name) one with sparse(texts), sparse_query(text) and
    requires_idf. rss() returns the process memory in bytes.
    """
    rss = rss or _process_rss
    say = progress or (lambda message: None)
    usable, skipped = check_questions(questions, chunks)
    if not usable:
        raise QuestionFileError(
            "None of the questions point to a page that has chunks; check the file paths."
        )
    comparison = Comparison(course_code, len(chunks), usable, skipped, limit=limit,
                            prefetch=prefetch, hybrid_sparse=hybrid_sparse)
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    depth = max(limit, prefetch)

    def run(kind: str, model: str, loader: Callable[[str], object]) -> _Run:
        say(f"{kind}: {model}")
        current = model == (config.EMBEDDING_MODEL if kind == DENSE else config.SPARSE_MODEL)
        outcome = _run_model(client, kind, model, loader, course_code, chunks, usable,
                             depth, rss, current)
        if outcome.rankings is not None:
            outcome.result.recall, outcome.result.mrr = score(
                outcome.rankings, usable, by_id, limit
            )
        return outcome

    dense_runs = {model: run(DENSE, model, load_dense) for model in dense_models}
    # The hybrid's sparse model is run even if it is not one of the candidates.
    sparse_names = list(dict.fromkeys([*sparse_models, hybrid_sparse]))
    sparse_runs = {model: run(SPARSE, model, load_sparse) for model in sparse_names}

    hybrid_runs = [
        _hybrid(dense_runs[model], sparse_runs[hybrid_sparse], usable, by_id, limit, prefetch)
        for model in dense_models
    ]
    comparison.results = (
        [dense_runs[m].result for m in dense_models]
        + [sparse_runs[m].result for m in sparse_models]
        + [h.result for h in hybrid_runs]
    )
    every_run = [*dense_runs.values(), *sparse_runs.values(), *hybrid_runs]
    comparison.missed_by_all = _missed_by_all(every_run, usable, by_id, limit)
    return comparison


def _run_model(
    client, kind, model, loader, course_code, chunks, questions, depth, rss, current
) -> _Run:
    result = Result(kind, model, current=current)
    loaded = None
    try:
        before = rss()
        loaded = loader(model)
        after_load = rss()
        name = eval_collection(kind, model)
        start = time.perf_counter()
        _index(client, name, kind, loaded, chunks)
        result.index_seconds = time.perf_counter() - start
        result.memory_mb = (max(after_load, rss()) - before) / 2**20

        using = config.DENSE_VECTOR if kind == DENSE else config.SPARSE_VECTOR
        rankings, seconds = [], 0.0
        for question in questions:
            start = time.perf_counter()
            hits = vector_index.search(
                client, name, loaded, question.text, course_code, using, limit=depth
            )
            seconds += time.perf_counter() - start
            rankings.append([hit.chunk_id for hit in hits])
        result.query_ms = seconds / len(questions) * 1000
        return _Run(result, rankings)
    # Model loading can fail in many ways (download, disk, ONNX runtime). One
    # failing model is reported in the table instead of stopping the comparison.
    except Exception as error:
        result.error = _short_error(error)
        return _Run(result)
    finally:
        del loaded
        gc.collect()  # let the next model's memory figure start from a lower base


def _hybrid(dense: _Run, sparse: _Run, questions, by_id, limit, prefetch) -> _Run:
    d, s = dense.result, sparse.result
    result = Result(HYBRID, f"{d.model} + {s.model}", current=d.current and s.current)
    if d.failed or s.failed:
        which = DENSE if d.failed else SPARSE
        result.error = f"needs both models, and the {which} model failed"
        return _Run(result)
    rankings, seconds = [], 0.0
    for dense_ranking, sparse_ranking in zip(dense.rankings, sparse.rankings):
        start = time.perf_counter()
        fused = rrf([dense_ranking[:prefetch], sparse_ranking[:prefetch]], limit=limit)
        seconds += time.perf_counter() - start
        rankings.append([chunk_id for chunk_id, _ in fused])
    result.recall, result.mrr = score(rankings, questions, by_id, limit)
    # Both searches run for every question, so their costs add up.
    result.index_seconds = d.index_seconds + s.index_seconds
    result.memory_mb = d.memory_mb + s.memory_mb
    result.query_ms = d.query_ms + s.query_ms + seconds / len(questions) * 1000
    return _Run(result, rankings)


def _missed_by_all(runs: list[_Run], questions, by_id, limit) -> list[Question]:
    working = [run.rankings for run in runs if run.rankings is not None]
    if not working:
        return []
    return [
        question
        for i, question in enumerate(questions)
        if all(first_correct_rank(r[i], question, by_id, limit) is None for r in working)
    ]


# ------------------------------------------------------------ indexing


def eval_collection(kind: str, model: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")
    return f"eval__{kind}__{slug}"


def _index(client: QdrantClient, name: str, kind: str, model, chunks: list[Chunk]) -> None:
    """Build the model's collection from scratch, so indexing time is measured.

    The collection holds only this model's vector, under the vector name that
    vector_index.search() expects for its kind.
    """
    if client.collection_exists(name):
        client.delete_collection(name)  # evaluation copy only; rebuilt every run
    if kind == DENSE:
        client.create_collection(
            name,
            vectors_config={
                config.DENSE_VECTOR: models.VectorParams(
                    size=model.dense_size, distance=models.Distance.COSINE
                )
            },
        )
    else:
        # IDF only where the model needs it (BM25, miniCOIL); SPLADE weights words itself.
        modifier = models.Modifier.IDF if model.requires_idf else None
        client.create_collection(
            name,
            vectors_config={},
            sparse_vectors_config={
                config.SPARSE_VECTOR: models.SparseVectorParams(modifier=modifier)
            },
        )
    for start in range(0, len(chunks), config.EMBED_BATCH):
        batch = chunks[start : start + config.EMBED_BATCH]
        texts = [chunk.embedding_text() for chunk in batch]
        if kind == DENSE:
            vectors = [{config.DENSE_VECTOR: v} for v in model.dense(texts)]
        else:
            vectors = [
                {config.SPARSE_VECTOR: models.SparseVector(indices=v.indices, values=v.values)}
                for v in model.sparse(texts)
            ]
        client.upsert(
            name,
            points=[
                models.PointStruct(id=chunk.chunk_id, vector=vector, payload=chunk.payload())
                for chunk, vector in zip(batch, vectors)
            ],
        )


def _process_rss() -> int:
    import psutil

    return psutil.Process().memory_info().rss


def _short_error(error: Exception) -> str:
    text = " ".join(f"{type(error).__name__}: {error}".split())
    limit = config.REPORT_ERROR_CHARS
    return text if len(text) <= limit else text[: limit - 3] + "..."


# ------------------------------------------------------------------- report


def format_report(comparison: Comparison) -> str:
    c = comparison
    n = len(c.questions)
    from_papers = sum(q.source == "paper" for q in c.questions)
    lines = [
        f"# Embedding model comparison: {c.course_code}",
        "",
        f"- Questions scored: {n} ({from_papers} from papers, {n - from_papers} in own words)"
        f"; left out: {len(c.skipped)}",
        f"- Chunks searched: {c.chunks}",
        "- A result is correct when it comes from the question's file and one of its pages, "
        "or from one of the places in its 'also' column.",
        f"- Recall@{c.limit}: share of questions with a correct result in the top {c.limit}. "
        f"MRR: mean of 1 / rank of the first correct result in the top {c.limit} "
        "(0 when there is none).",
        f"- Hybrid: the top {c.prefetch} results of the dense model and of "
        f"{c.hybrid_sparse}, fused with our reciprocal rank fusion (k = {config.RRF_K}). "
        "Its times and memory are the sums of both models'.",
        "- Times are from this laptop. Query time is per question and includes embedding "
        "the question. Memory is the rise in process memory (RSS) while the model was "
        "loaded and indexing; it is approximate, because freed memory is not always "
        "returned to the system.",
        "",
        f"> With {n} questions, one question is worth {100 / n:.1f} percentage points of "
        "recall. Differences of one or two questions are noise, so small differences "
        "here mean nothing. Change models only if one is clearly better and fits.",
        "",
        f"| Kind | Model | Recall@{c.limit} | MRR | Indexing (s) | Query (ms) | Memory (MB) |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in c.results:
        model = f"{r.model} (current)" if r.current else r.model
        if r.failed:
            lines.append(f"| {r.kind} | {model} | failed: {_cell(r.error)} | | | | |")
            continue
        lines.append(
            f"| {r.kind} | {model} | {r.recall:.0%} | {r.mrr:.3f} | {r.index_seconds:.1f} "
            f"| {r.query_ms:.1f} | {r.memory_mb:.0f} |"
        )
    if c.skipped:
        lines += ["", "## Questions left out", ""]
        lines += [f"- Row {q.row}: {_cell(reason)}" for q, reason in c.skipped]
    if c.missed_by_all:
        lines += ["", f"## Not found in the top {c.limit} by any configuration", ""]
        lines += [f"- Row {q.row}: {_cell(q.text)}" for q in c.missed_by_all]
    return "\n".join(lines) + "\n"


def write_report(path: Path, comparison: Comparison) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(format_report(comparison), encoding="utf-8")


def _cell(text: str) -> str:
    """Text safe inside a Markdown table cell or list item."""
    return " ".join(text.split()).replace("|", "\\|")
