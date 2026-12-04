"""Evaluate the doubt chat on the owner's question files (laptop only, Phase 3).

    python -m scripts.evaluate_chat run --course CE361

Compares dense, hybrid and hybrid+rerank search: recall, refusal accuracy with a
threshold tuned on one half of the questions and reported on the other. If the
LLM is allowed (config.LLM_ALLOWED), it also writes answers for the owner to
grade for faithfulness: data/eval/<course>_faithfulness.csv.

    python -m scripts.evaluate_chat compare --course CE361

Asks PrepPath and plain Gemini (no course passages) the answer set's report-half
questions, writes a blind grading sheet for the owner and the report
data/reports/<course>_comparison.md (preppath/chat/baseline.py). The answers
are saved, so running it again after grading only rebuilds the report.

    python -m scripts.evaluate_chat numericals --course CE361 --label before

Asks Ask every approved generated numerical practice question and checks the
number against the calculator's answer, with the Gemini calls and seconds per
answer (preppath/chat/numericals.py, Phase 10). Saved after each answer: run it
again to go on after Gemini's free limit.

Needs the local index from `python -m scripts.index run`. Close the chat app
first: only one program can open the local index at a time.
"""

import argparse
import json
import os
import sys

from preppath import config
from preppath.chat import baseline, evaluate, numericals, student_eval
from preppath.chat.chat import Chat
from preppath.chat.llm import CountedLLM, load_llm
from preppath.chat.search import RERANKED, Reranker, Searcher
from preppath.index import compare, vector_index
from preppath.index.embed import FastEmbedder
from preppath.ingest.courses import load_courses
from preppath.ingest.pipeline import CourseFiles


def main(argv: list[str] | None = None, searcher=None, llm=None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath chat evaluation (laptop only)")
    parser.add_argument("command", choices=("run", "compare", "chats", "numericals"))
    parser.add_argument("--label", default="latest",
                        help="chats, numericals: name of this run in the report, e.g. before or after")
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    parser.add_argument("--again", action="store_true",
                        help="compare: ask both systems again instead of reusing the saved answers")
    parser.add_argument("--agent", action="store_true",
                        help="chats, numericals: agentic Ask (Phase 10), whatever AGENT_ENABLED says")
    args = parser.parse_args(argv)
    _utf8_console()
    try:
        if args.command == "compare":
            return _compare(args.course, args.again, searcher, llm)
        if args.command == "chats":
            return _chats(args.course, args.label, searcher, llm, args.agent)
        if args.command == "numericals":
            return _numericals(args.course, args.label, searcher, llm, args.agent)
        return _run(args.course, searcher, llm)
    except (OSError, ValueError, RuntimeError) as error:  # includes bad question files
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


comparison_files = baseline.comparison_files  # kept here for the command's users


def _compare(course: str, again: bool, searcher, llm) -> int:
    """PrepPath and plain Gemini on the answer set's report half (preppath/chat/baseline.py)."""
    courses = load_courses(config.COURSES_FILE)
    if course not in courses:
        print(f"Unknown course {course!r}.", file=sys.stderr)
        return 1
    files = CourseFiles(course, config.DATA_DIR)
    paths = comparison_files(course, files.data_dir)
    items = evaluate.load_items(compare.questions_path(files),
                                evaluate.answer_questions_path(course, files.data_dir))
    if paths["answers"].exists() and not again:
        rows = baseline.load_rows(paths["answers"])
        print(f"Using the saved answers in {paths['answers']} (--again asks again).")
    else:
        client = None
        if searcher is None or llm is None:
            config.load_env()
            llm = load_llm()
            if llm is None:
                print("The comparison needs Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.",
                      file=sys.stderr)
                return 1
            client = vector_index.open_local()
            name = vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL)
            print("Loading the search models...")
            searcher = Searcher(client, name, FastEmbedder(), Reranker())
        try:
            chat = Chat(searcher, course, llm, RERANKED)  # as the deployed app: threshold from config
            name = courses[course].name
            print(f"Asking PrepPath and plain Gemini {len(baseline.questions(items))} questions...")
            rows = baseline.compare(items, {
                baseline.PREPPATH: lambda q: baseline.preppath_answer(chat, q),
                baseline.PLAIN: lambda q: baseline.plain_answer(llm, course, name, q),
            })
        finally:
            if client is not None:
                client.close()
        baseline.save_rows(rows, paths["answers"])
    if not paths["sheet"].exists():
        sheet, key = baseline.blind_sheet(rows, seed=course)
        baseline.write_blind(sheet, key, paths["sheet"], paths["key"])
        print(f"Wrote {len(sheet)} answer pairs to grade blind: {paths['sheet']}")
    blind = None
    if paths["key"].exists():
        key = json.loads(paths["key"].read_text(encoding="utf-8"))
        blind = baseline.blind_scores(baseline.read_blind(paths["sheet"]), key)
    paths["report"].parent.mkdir(parents=True, exist_ok=True)
    paths["report"].write_text(baseline.format_report(course, rows, blind), encoding="utf-8")
    for system in baseline.SYSTEMS:
        s = baseline.summarize(rows, system)
        accuracy = "-" if s.refusal_accuracy is None else f"{s.refusal_accuracy:.0%}"
        print(f"{baseline.SYSTEMS[system]:13} refusal accuracy {accuracy}, wrongly refused "
              f"{len(s.wrongly_refused)}, wrongly answered {len(s.wrongly_answered)}, errors {s.errors}")
    print(f"Report: {paths['report']}")
    return 0


def _chats(course: str, label: str, searcher, llm, agent: bool = False) -> int:
    """Student-style conversations (preppath/chat/student_eval.py), saved under a label so
    runs before and after a change are reported side by side."""
    if load_courses(config.COURSES_FILE).get(course) is None:
        print(f"Unknown course {course!r}.", file=sys.stderr)
        return 1
    eval_dir = config.DATA_DIR / config.EVAL_DIR.name
    chats_file = eval_dir / f"{course}_student_chats.json"
    if not chats_file.exists():
        print(f"No conversations yet: {chats_file}", file=sys.stderr)
        return 1
    chats = student_eval.load_chats(chats_file)
    results = eval_dir / f"{course}_student_chats_{label}.json"
    # A run stopped by Gemini's free limit goes on: finished conversations are kept.
    saved = student_eval.load_results(results) if results.exists() else None
    if any(not student_eval.finished(saved, number, turns) for number, turns in enumerate(chats)):
        client = None
        if searcher is None or llm is None:
            config.load_env()
            llm = load_llm()
            if llm is None:
                print("The conversations need Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.",
                      file=sys.stderr)
                return 1
            client = vector_index.open_local()
            print("Loading the search models...")
            searcher = Searcher(client, vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL),
                                FastEmbedder(), Reranker())
        try:
            chat = Chat(searcher, course, CountedLLM(llm), RERANKED, agent=agent, **chat_extras(course))
            print(f"Playing {len(chats)} conversations ({sum(map(len, chats))} turns)...")
            student_eval.play(chat, chats, saved=saved)
        finally:
            if client is not None:
                client.close()
        student_eval.save(chats, results)
    else:
        print(f"Every conversation in {results.name} is finished; delete it to ask again.")
        chats = saved
    runs = {}
    for path in sorted(eval_dir.glob(f"{course}_student_chats_*.json"), key=lambda p: p.stat().st_mtime):
        runs[path.stem.removeprefix(f"{course}_student_chats_")] = student_eval.load_results(path)
    report = config.DATA_DIR / config.REPORTS_DIR.name / f"{course}_student_chats.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(student_eval.format_report(course, runs), encoding="utf-8")
    s = student_eval.summary(chats)
    print(f"{label}: helped {s['helped']} of {s['deserve']}, as expected {s['as_expected']} of {s['turns']}, "
          f"follow-ups helped {s['follow_ups_helped']} of {s['follow_ups']}, "
          f"{s['calls']} Gemini calls and {s['seconds']} s per turn, tools used in {s['used_tools']} turns")
    print(f"Report: {report}")
    return 0


def _numericals(course: str, label: str, searcher, llm, agent: bool = False) -> int:
    """Phase 10: does Ask reach the right number? Saved under a label (before, after)."""
    if load_courses(config.COURSES_FILE).get(course) is None:
        print(f"Unknown course {course!r}.", file=sys.stderr)
        return 1
    questions = numericals.load_questions(course, config.DATA_DIR / config.PRACTICE_DIR.name)
    if not questions:
        print(f"No published numerical questions for {course} on this laptop.", file=sys.stderr)
        return 1
    eval_dir = config.DATA_DIR / config.EVAL_DIR.name
    results = eval_dir / f"{course}_numericals_{label}.json"
    client = None
    if searcher is None or llm is None:
        config.load_env()
        llm = load_llm()
        if llm is None:
            print("The check needs Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.", file=sys.stderr)
            return 1
        client = vector_index.open_local()
        print("Loading the search models...")
        searcher = Searcher(client, vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL),
                            FastEmbedder(), Reranker())
    counter = numericals.CountingLLM(llm)
    try:
        chat = Chat(searcher, course, counter, RERANKED, agent=agent, **chat_extras(course))
        print(f"{len(questions)} numerical questions; answers so far are kept in {results.name}.")
        _, stopped = numericals.run(chat, counter, questions, results)
    finally:
        if client is not None:
            client.close()
    runs = {}
    for path in sorted(eval_dir.glob(f"{course}_numericals_*.json"), key=lambda p: p.stat().st_mtime):
        runs[path.stem.removeprefix(f"{course}_numericals_")] = numericals.rescore(numericals.load_results(path))
    report = config.DATA_DIR / config.REPORTS_DIR.name / f"{course}_numericals.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(numericals.format_report(course, runs), encoding="utf-8")
    s = numericals.summary(runs[label])
    print(f"{label}: right {s['right']} of {s['answered']} (final number right {s['final_right']}), "
          f"{s['errors']} errors, {s['calls']} Gemini calls and {s['seconds']} s per answer")
    if stopped:
        print("Stopped: Gemini's free limit is used up. Run the same command later to go on.")
    print(f"Report: {report}")
    return 0


def chat_extras(course: str) -> dict:
    """Extra Chat arguments, as the app gives them: the course facts from the topics
    and past-paper questions last published from this laptop, and those rows for the
    agent's past_papers tool."""
    from preppath.chat.facts import course_facts
    from preppath.topics.publish import PublishedCopy

    published = PublishedCopy(config.TOPICS_DIR)
    topics, questions = published.topics(), published.questions(course)
    return {"facts": course_facts(course, topics, questions), "topics": topics, "questions": questions}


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
