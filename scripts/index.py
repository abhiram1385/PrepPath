"""Parse, chunk and index a course's approved files (laptop only, Phase 2).

    python -m scripts.index run --course CE361             parse, chunk, index
    python -m scripts.index run --course CE361 --no-index  parse and chunk only

Only files approved in the review CSV are used. The index is a local Qdrant
folder under data/; nothing is sent to any cloud service.
"""

import argparse
import os
import sys
import time

from preppath import config
from preppath.index import pipeline
from preppath.index.parse import ParseError
from preppath.ingest.courses import load_courses
from preppath.ingest.pipeline import CourseFiles
from preppath.ingest.review import ReviewFileError
from preppath.ingest.store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath indexing (laptop only)")
    parser.add_argument("command", choices=("run",))
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    parser.add_argument(
        "--no-index", action="store_true", help="parse and chunk, but do not embed"
    )
    args = parser.parse_args(argv)
    _utf8_console()
    try:
        return _run(args)
    except (ReviewFileError, ParseError, OSError, ValueError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    courses = load_courses(config.COURSES_FILE)
    if args.course not in courses:
        known = ", ".join(sorted(courses)) or "none"
        print(f"Unknown course {args.course!r}. Courses listed: {known}.", file=sys.stderr)
        return 1
    files = CourseFiles(args.course, config.DATA_DIR)
    if not files.review_csv.exists():
        print(
            f"No review file yet. Run: python -m scripts.ingest review --course {args.course}",
            file=sys.stderr,
        )
        return 1

    embedder = None
    if not args.no_index:
        from preppath.index.embed import FastEmbedder

        print("Loading the embedding models (downloaded once, about 80 MB)...")
        embedder = FastEmbedder()

    start = time.time()

    def progress(number: int, total: int, result: pipeline.FileResult) -> None:
        if result.skipped:
            note = f"skipped: {result.skipped}"
        else:
            cached = ", from cache" if result.from_cache else ""
            poor = f", {len(result.poor_pages)} poorly read" if result.poor_pages else ""
            note = f"{result.pages} pages, {result.chunks} chunks{poor}{cached}"
        minutes = (time.time() - start) / 60
        print(f"[{number}/{total}] {minutes:5.1f} min  {result.path}: {note}", flush=True)

    with Store(files.database) as store:
        summary = pipeline.run(store, args.course, files, embedder, progress=progress)

    used = summary.used
    print()
    print(f"Files used: {len(used)}, skipped: {len(summary.skipped)}")
    print(f"Pages: {sum(f.pages for f in used)}, "
          f"poorly read: {sum(len(f.poor_pages) for f in used)}")
    print(f"Chunks: {sum(f.chunks for f in used)}")
    if summary.sync:
        s = summary.sync
        print(f"Index {summary.collection}: {s.added} added, {s.removed} removed, "
              f"{s.kept} unchanged")
    print(f"Report: {files.data_dir / 'reports' / f'{args.course}_index.md'}")
    return 0


def _utf8_console() -> None:
    """Windows consoles default to cp1252, which cannot print some file names."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


if __name__ == "__main__":
    sys.exit(main())
