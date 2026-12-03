"""Generate and check a course's practice questions (laptop only, Phase 7).

    python -m scripts.practice generate --course CE361                    every topic without questions
    python -m scripts.practice generate --course CE361 --topic darcys-law    one topic
    python -m scripts.practice generate --course CE361 --replace          all again (the owner's review is lost)
    python -m scripts.practice check --course CE361                       run our checks again on saved questions
    python -m scripts.practice status --course CE361                      each question's status and notes
    python -m scripts.practice hints --course CE361                       hints for the reviewed past-paper questions
    python -m scripts.practice publish --course CE361 [--write]           approved questions and hints to Supabase

Needs the reviewed topic graph, the chunk tags (scripts.topics tag), QDRANT_URL
(passages are the chunks the deployed chat can cite) and GEMINI_API_KEY.
Questions are saved to data/practice/<course>/<topic>.json. For a topic whose
questions exist, only those the owner marked "redo" on the review page are
written again (with the owner's notes); the rest are kept. Past-paper hints work
the same way and are saved to data/practice/<course>/pyq_hints/<topic>.json.
Publishing writes all of the course's question rows (needs the laptop's secret
key and supabase/migrations/0004_phase7.sql); run it again after
`scripts.topics publish`, which writes the past-paper rows without hints.
"""

import argparse
import sys
from dataclasses import asdict, replace

from preppath import config
from preppath.chat.llm import LLMError, load_llm
from preppath.index.chunk_store import ChunkStore
from preppath.ingest.pipeline import CourseFiles
from preppath.lessons.passages import enough, rebuild, topic_passages
from preppath.practice import hints as pyq_hints
from preppath.practice import publish
from preppath.practice import questions as practice
from preppath.topics import papers
from preppath.topics.publish import question_rows
from preppath.topics import tagging
from scripts.lessons import _with_retries
from scripts.topics import _cloud_chunk_ids, _reviewed_graph, questions_file, secret_client, tags_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath practice questions (laptop only)")
    parser.add_argument("command", choices=("generate", "check", "status", "hints", "publish"))
    parser.add_argument("--course", required=True)
    parser.add_argument("--topic", help="only this topic ID")
    parser.add_argument("--replace", action="store_true",
                        help="generate every question again (the owner's review is lost)")
    parser.add_argument("--write", action="store_true",
                        help="publish: write to Supabase (without it, only show what would be written)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "generate":
            return _generate(args)
        if args.command == "check":
            return _check(args.course)
        if args.command == "hints":
            return _hints(args)
        if args.command == "publish":
            return _publish(args.course, args.write)
        return _status(args.course)
    except (LLMError, OSError, ValueError, config.MissingSettingsError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


def _generate(args) -> int:
    course = args.course
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    topics = [t for t in topic_graph.topics if args.topic in (None, t.topic_id)]
    if not topics:
        print(f"No topic {args.topic!r} in {course}.", file=sys.stderr)
        return 1
    config.load_env()
    llm = load_llm()
    if llm is None:
        print("Practice questions need Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.",
              file=sys.stderr)
        return 1
    citable = _cloud_chunk_ids(course)
    if citable is None:
        return 1
    tags = tagging.load_tags(tags_file(course))
    with ChunkStore(CourseFiles(course).database) as store:
        chunks = store.chunks(course)
    texts = {c.chunk_id: c.text for c in chunks}
    made = 0
    for topic in topics:
        path = practice.questions_file(course, topic.topic_id)
        earlier = practice.load(path) if path.exists() and not args.replace else None
        if earlier and not any(q["status"] == practice.REDO for q in earlier.questions):
            print(f"  kept     {topic.name} ({len(earlier.questions)} questions)")
            continue
        if earlier:
            passages = rebuild(earlier.passages, texts)  # kept questions cite these numbers
        else:
            passages = topic_passages(topic.topic_id, tags, chunks, citable)
        if not enough(passages):
            print(f"  skipped  {topic.name}: not enough material "
                  f"({sum(len(p.text) for p in passages)} characters)")
            continue
        result = _with_retries(lambda: practice.generate(course, topic, passages, llm, earlier))
        practice.save(result, path)
        made += 1
        flagged = sum(bool(q["notes"]) for q in result.questions)
        print(f"  {'ok' if not flagged and not result.notes else 'notes':8} {topic.name}: "
              f"{len(result.questions)} questions, {flagged} with notes" +
              "".join(f"; {note}" for note in result.notes))
    print(f"Wrote questions for {made} topics. Saved in {config.PRACTICE_DIR / course}. "
          "Review: python -m streamlit run scripts/practice_app.py")
    return 0


def _hints(args) -> int:
    """Hints for the reviewed past-paper questions, grouped by each question's first
    topic (one LLM call per topic). Approved hints are kept; missing ones and those
    the owner marked "redo" are written."""
    course = args.course
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    reviewed = [asdict(q) for q in papers.load_questions(questions_file(course), topic_graph) if q.reviewed]
    groups: dict[str, list[dict]] = {}
    for q in reviewed:
        groups.setdefault(q["topic_ids"][0], []).append(q)
    config.load_env()
    llm = load_llm()
    if llm is None:
        print("Hints need Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.", file=sys.stderr)
        return 1
    citable = _cloud_chunk_ids(course)
    if citable is None:
        return 1
    tags = tagging.load_tags(tags_file(course))
    with ChunkStore(CourseFiles(course).database) as store:
        chunks = store.chunks(course)
    texts = {c.chunk_id: c.text for c in chunks}
    names = topic_graph.by_id()
    for topic_id, questions in groups.items():
        if args.topic not in (None, topic_id):
            continue
        path = pyq_hints.hints_file(course, topic_id)
        earlier = pyq_hints.load(path) if path.exists() and not args.replace else None
        kept = [h for h in (earlier.hints if earlier else []) if h["status"] != pyq_hints.REDO]
        asked = [q for q in questions if q["question_id"] not in {h["question_id"] for h in kept}]
        if not asked:
            print(f"  kept     {names[topic_id].name} ({len(kept)} hints)")
            continue
        passages = (rebuild(earlier.passages, texts) if earlier
                    else topic_passages(topic_id, tags, chunks, citable))
        result = _with_retries(lambda: pyq_hints.generate(course, names[topic_id], asked, passages, llm))
        result = replace(result, hints=kept + result.hints)
        pyq_hints.save(result, path)
        flagged = sum(bool(h["notes"]) for h in result.hints)
        print(f"  {'ok' if not flagged and not result.notes else 'notes':8} {names[topic_id].name}: "
              f"{len(asked)} hints written, {flagged} with notes" + "".join(f"; {n}" for n in result.notes))
    return 0


def _publish(course: str, write: bool) -> int:
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    folder = config.PRACTICE_DIR / course
    generated = [practice.load(p) for p in sorted(folder.glob("*.json"))] if folder.exists() else []
    hint_files = sorted((folder / "pyq_hints").glob("*.json")) if folder.exists() else []
    hints = [pyq_hints.load(p) for p in hint_files]
    pyq = publish.with_hints(question_rows(course, papers.load_questions(questions_file(course), topic_graph)),
                             hints)
    made = publish.generated_rows(course, generated, {t.topic_id for t in topic_graph.topics})
    rows = pyq + made
    print(f"{len(pyq)} reviewed past-paper questions ({sum(bool(r['hint']) for r in pyq)} with an approved "
          f"hint); {len(made)} approved generated questions "
          f"({sum(r['quick'] for r in made)} quick ones for the diagnostic).")
    if not write:
        print("Nothing written. Add --write to write these rows to Supabase.")
        return 0
    client = secret_client()
    if client is None:
        return 1
    try:
        written, removed = publish.publish(client, course, rows)
    except Exception as error:  # postgrest's APIError and network errors; never holds the key
        print(f"Stopped: Supabase refused the write: {getattr(error, 'message', error)} "
              "(has supabase/migrations/0004_phase7.sql been run?)", file=sys.stderr)
        return 1
    publish.PublishedQuestions(config.PRACTICE_DIR).save(course, rows)
    print(f"Supabase: {written} questions written, {removed} removed.")
    return 0


def _check(course: str) -> int:
    """Our checks again on every saved question (after the checks change): no LLM.
    The owner's decisions are kept; only the notes are replaced."""
    paths = _paths(course)
    if not paths:
        return 1
    with ChunkStore(CourseFiles(course).database) as store:
        texts = {c.chunk_id: c.text for c in store.chunks(course)}
    total = passed = 0
    for path in paths:
        item = practice.load(path)
        passages = rebuild(item.passages, texts)
        checked = [dict(q, notes=practice.check_question(q, passages)) for q in item.questions]
        changed = replace(item, questions=checked, notes=practice.topic_notes(checked))
        if changed != item:
            practice.save(changed, path)
            print(f"  {item.topic_id}: notes changed")
        total += len(checked)
        passed += sum(not q["notes"] for q in checked)
    print(f"{passed} of {total} questions pass every check.")
    return 0


def _status(course: str) -> int:
    paths = _paths(course)
    if not paths:
        return 1
    counts: dict[str, int] = {}
    for path in paths:
        item = practice.load(path)
        print(f"  {item.topic_id}" + "".join(f"  [{note}]" for note in item.notes))
        for q in item.questions:
            counts[q["status"]] = counts.get(q["status"], 0) + 1
            kind = "quick " + q["kind"] if q.get("quick") else q["kind"]
            print(f"    {q['status']:10} {q['question_id']} ({kind})"
                  + "".join(f"\n        - {note}" for note in q["notes"]))
    print(", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    return 0


def _paths(course: str) -> list:
    folder = config.PRACTICE_DIR / course
    paths = sorted(folder.glob("*.json")) if folder.exists() else []
    if not paths:
        print(f"No practice questions yet. Run: python -m scripts.practice generate --course {course}")
    return paths


if __name__ == "__main__":
    sys.exit(main())
