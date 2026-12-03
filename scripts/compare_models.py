"""Compare embedding models on the owner's question set (laptop only, Phase 2).

    python -m scripts.compare_models template --course CE361   write the question CSV
    python -m scripts.compare_models run --course CE361        index, search, report
    python -m scripts.compare_models run --course CE351 --skip prithivida/Splade_PP_en_v1

`--skip` leaves out a candidate model (repeat it for several), to save time; the
current models cannot be skipped. The report names the models left out.

`run` needs the course's chunks, made by `python -m scripts.index run`. Each
model is indexed into a separate Qdrant folder under data/eval/, never the real
index. Models are downloaded once into data/models; nothing goes to the cloud.
"""

import argparse
import os
import sys

from preppath import config
from preppath.index import compare, embed, vector_index
from preppath.index.chunk_store import ChunkStore
from preppath.ingest.courses import load_courses
from preppath.ingest.pipeline import CourseFiles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath model comparison (laptop only)")
    parser.add_argument("command", choices=("template", "run"))
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    parser.add_argument("--skip", action="append", default=[], metavar="MODEL",
                        help="run: leave out this candidate model (repeat for several)")
    args = parser.parse_args(argv)
    _utf8_console()
    try:
        return _execute(args)
    except (OSError, ValueError) as error:  # includes a bad question file
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


def _execute(args: argparse.Namespace) -> int:
    courses = load_courses(config.COURSES_FILE)
    if args.course not in courses:
        known = ", ".join(sorted(courses)) or "none"
        print(f"Unknown course {args.course!r}. Courses listed: {known}.", file=sys.stderr)
        return 1
    files = CourseFiles(args.course, config.DATA_DIR)
    questions_file = compare.questions_path(files)

    if args.command == "template":
        if not compare.write_template(questions_file):
            print(f"{questions_file} already exists; it was not changed.", file=sys.stderr)
            return 1
        print(f"Question file: {questions_file}")
        print("Delete the two example rows, add 30 to 40 questions with the file path "
              "(as in the review CSV) and the page(s) that answer each, and save as "
              "CSV UTF-8.")
        return 0

    if not questions_file.exists():
        print(
            f"No question file yet. Run: python -m scripts.compare_models template "
            f"--course {args.course}",
            file=sys.stderr,
        )
        return 1
    questions = compare.load_questions(questions_file)

    no_chunks = (
        f"No chunks for {args.course} yet. Run: python -m scripts.index run "
        f"--course {args.course}"
    )
    if not files.database.exists():  # opening it would create an empty database
        print(no_chunks, file=sys.stderr)
        return 1
    with ChunkStore(files.database) as store:
        chunks = store.chunks(args.course)
    if not chunks:
        print(no_chunks, file=sys.stderr)
        return 1

    try:
        dense_models, sparse_models = chosen_models(args.skip)
    except ValueError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    cache_dir = files.data_dir / config.MODELS_DIR.name
    print(f"{len(questions)} questions, {len(chunks)} chunks.")
    print(f"Models not yet in {cache_dir} are downloaded first (over 1 GB in all).")
    client = vector_index.open_local(compare.eval_qdrant_dir(files))
    try:
        result = compare.compare(
            args.course,
            chunks,
            questions,
            client,
            load_dense=lambda model: embed.DenseModel(model, cache_dir),
            load_sparse=lambda model: embed.SparseModel(model, cache_dir),
            progress=lambda step: print(f"  {step}", flush=True),
            dense_models=dense_models,
            sparse_models=sparse_models,
        )
    finally:
        client.close()

    report = compare.report_path(files)
    compare.write_report(report, result)
    if args.skip:
        with open(report, "a", encoding="utf-8") as file:
            file.write(f"\nLeft out on request (--skip): {', '.join(sorted(set(args.skip)))}.\n")
    print()
    for skipped, reason in result.skipped:
        print(f"Left out row {skipped.row}: {reason}")
    for r in result.results:
        if r.failed:
            print(f"{r.kind:6}  {r.model}: failed: {r.error}")
        else:
            print(f"{r.kind:6}  {r.model}: recall@{result.limit} {r.recall:.0%}, "
                  f"MRR {r.mrr:.3f}")
    print(f"Report: {report}")
    return 0


def chosen_models(skip: list[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The candidate models without the skipped ones. The current models always run."""
    skip = set(skip)
    unknown = skip - set(config.DENSE_CANDIDATES) - set(config.SPARSE_CANDIDATES)
    if unknown:
        raise ValueError(f"not a candidate model: {', '.join(sorted(unknown))}")
    current = skip & {config.EMBEDDING_MODEL, config.SPARSE_MODEL}
    if current:
        raise ValueError(f"the current model cannot be skipped: {', '.join(sorted(current))}")
    return (tuple(m for m in config.DENSE_CANDIDATES if m not in skip),
            tuple(m for m in config.SPARSE_CANDIDATES if m not in skip))


def _utf8_console() -> None:
    """Windows consoles default to cp1252, which cannot print some file names."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


if __name__ == "__main__":
    sys.exit(main())
