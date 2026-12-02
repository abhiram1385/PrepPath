"""Evaluate the doubt chat on the owner's question files (laptop only, Phase 3).

    python -m scripts.evaluate_chat run --course CE361

Compares dense, hybrid and hybrid+rerank search: recall, refusal accuracy with a
threshold tuned on one half of the questions and reported on the other. If the
LLM is allowed (config.LLM_ALLOWED), it also writes answers for the owner to
grade for faithfulness: data/eval/<course>_faithfulness.csv.

Needs the local index from `python -m scripts.index run`. Close the chat app
first: only one program can open the local index at a time.
"""

import argparse
import os
import sys

from preppath import config
from preppath.chat import evaluate
from preppath.chat.chat import Chat
from preppath.chat.llm import load_llm
from preppath.chat.search import RERANKED, Reranker, Searcher
from preppath.index import compare, vector_index
from preppath.index.embed import FastEmbedder
from preppath.ingest.courses import load_courses
from preppath.ingest.pipeline import CourseFiles


def main(argv: list[str] | None = None, searcher=None, llm=None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath chat evaluation (laptop only)")
    parser.add_argument("command", choices=("run",))
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    args = parser.parse_args(argv)
    _utf8_console()
    try:
        return _run(args.course, searcher, llm)
    except (OSError, ValueError, RuntimeError) as error:  # includes bad question files
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


def _run(course: str, searcher, llm) -> int:
    courses = load_courses(config.COURSES_FILE)
    if course not in courses:
        print(f"Unknown course {course!r}.", file=sys.stderr)
        return 1
    files = CourseFiles(course, config.DATA_DIR)
    items = evaluate.load_items(compare.questions_path(files),
                                evaluate.answer_questions_path(course, files.data_dir))
    report_half = sum(i.half == evaluate.REPORT for i in items)
    print(f"{len(items)} questions: {len(items) - report_half} to tune, "
          f"{report_half} to report.")

    client = None
    if searcher is None:
        config.load_env()
        client = vector_index.open_local()
        name = vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL)
        if not client.collection_exists(name):
            client.close()
            print(f"No index yet. Run: python -m scripts.index run --course {course}",
                  file=sys.stderr)
            return 1
        print("Loading the search models...")
        searcher = Searcher(client, name, FastEmbedder(), Reranker())
        llm = load_llm()
    try:
        results = evaluate.evaluate(searcher, course, items,
                                    progress=lambda step: print(f"  {step}", flush=True))
        grades_file = files.data_dir / config.EVAL_DIR.name / f"{course}_faithfulness.csv"
        if llm is not None and not grades_file.exists():
            chat = Chat(searcher, course, llm, RERANKED, evaluate.best_threshold(results))
            count = evaluate.write_answers_for_grading(chat, items, grades_file)
            print(f"Wrote {count} answers to grade: {grades_file}")
    finally:
        if client is not None:
            client.close()

    report = files.data_dir / config.REPORTS_DIR.name / f"{course}_chat_eval.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        evaluate.format_report(course, items, results, evaluate.read_grades(grades_file)),
        encoding="utf-8",
    )
    print()
    for r in results:
        accuracy = "-" if r.refusal_accuracy is None else f"{r.refusal_accuracy:.0%}"
        threshold = "-" if r.threshold is None else f"{r.threshold:.3f}"
        print(f"{r.mode:14} recall@{config.ANSWER_PASSAGES} {r.recall:.0%}  MRR {r.mrr:.3f}  "
              f"refusal accuracy {accuracy} (threshold {threshold})")
    print(f"Report: {report}")
    return 0


def _utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")


if __name__ == "__main__":
    sys.exit(main())
