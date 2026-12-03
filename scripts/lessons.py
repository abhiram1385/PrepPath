"""Generate and check a course's lessons (laptop only, Phase 6).

    python -m scripts.lessons generate --course CE361                   every topic without a lesson
    python -m scripts.lessons generate --course CE361 --topic darcys-law   one topic
    python -m scripts.lessons generate --course CE361 --replace         generate again, even approved ones
    python -m scripts.lessons check --course CE361                      run our checks again on saved lessons
    python -m scripts.lessons status --course CE361                     status and notes of each lesson
    python -m scripts.lessons publish --course CE361 [--write]          approved lessons to Supabase

Needs the reviewed topic graph, the chunk tags (scripts.topics tag), QDRANT_URL
(passages are the chunks the deployed chat can cite) and GEMINI_API_KEY. Lessons
are saved to data/lessons/<course>/<topic>.detailed.json. An existing lesson is
kept unless the owner marked it "redo" on the review page (their note then goes
into the prompt) or --replace is given. Publishing writes approved lessons only and
needs SUPABASE_URL and SUPABASE_SECRET_KEY in .env and the table from
supabase/migrations/0003_phase6.sql.
"""

import argparse
import sys
import time
from dataclasses import replace

from preppath import config
from preppath.chat.llm import LLMError, load_llm
from preppath.index.chunk_store import ChunkStore
from preppath.ingest.pipeline import CourseFiles
from preppath.lessons import lesson as lessons
from preppath.lessons.passages import enough, rebuild, topic_passages
from preppath.topics import tagging
from preppath.lessons import publish
from scripts.topics import _cloud_chunk_ids, _reviewed_graph, secret_client, tags_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath lessons (laptop only)")
    parser.add_argument("command", choices=("generate", "check", "status", "publish"))
    parser.add_argument("--course", required=True)
    parser.add_argument("--topic", help="only this topic ID")
    parser.add_argument("--write", action="store_true",
                        help="publish: write to Supabase (without it, only show what would be written)")
    parser.add_argument("--replace", action="store_true",
                        help="generate again even if a lesson exists (the owner's review is lost)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "generate":
            return _generate(args)
        if args.command == "check":
            return _check(args.course)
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
        print("Lessons need Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.",
              file=sys.stderr)
        return 1
    citable = _cloud_chunk_ids(course)
    if citable is None:
        return 1
    tags = tagging.load_tags(tags_file(course))
    with ChunkStore(CourseFiles(course).database) as store:
        chunks = store.chunks(course)
    names = topic_graph.by_id()
    made = passed = 0
    for topic in topics:
        path = lessons.lesson_file(course, topic.topic_id)
        earlier = lessons.load(path) if path.exists() else None
        if earlier and not args.replace and earlier.status != lessons.REDO:
            print(f"  kept     {topic.name} ({earlier.status})")
            continue
        feedback = earlier.review_note if earlier and earlier.status == lessons.REDO else ""
        passages = topic_passages(topic.topic_id, tags, chunks, citable)
        if not enough(passages):
            result = lessons.not_enough(course, topic.topic_id, passages)
        else:
            prerequisites = [names[p].name for p in topic.prerequisites]
            result = _with_retries(lambda: lessons.generate(course, topic, prerequisites, passages, llm,
                                                         feedback=feedback))
        lessons.save(result, path)
        made += 1
        passed += not result.notes
        print(f"  {'ok' if not result.notes else 'notes':8} {topic.name}: {len(passages)} passages"
              + (f"; {len(result.notes)} notes" if result.notes else ""))
    print(f"Generated {made} lessons, {passed} passed every check. Saved in "
          f"{config.LESSONS_DIR / course}. Review: python -m streamlit run scripts/lessons_app.py")
    return 0


def _check(course: str) -> int:
    """Our checks again on every saved lesson (after the checks change): no LLM.
    The owner's decision is kept; only the notes are replaced."""
    paths = sorted((config.LESSONS_DIR / course).glob("*.json"))
    if not paths:
        print(f"No lessons yet. Run: python -m scripts.lessons generate --course {course}")
        return 1
    with ChunkStore(CourseFiles(course).database) as store:
        texts = {c.chunk_id: c.text for c in store.chunks(course)}
    passed = 0
    for path in paths:
        item = lessons.load(path)
        if not item.content:  # not enough material: nothing to check
            continue
        notes = lessons.check(item.content, rebuild(item.passages, texts))
        if notes != item.notes:
            lessons.save(replace(item, notes=notes), path)
            print(f"  {item.topic_id}: {len(item.notes)} -> {len(notes)} notes")
        passed += not notes
    print(f"{passed} of {len(paths)} lessons pass every check.")
    return 0


def _publish(course: str, write: bool) -> int:
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    paths = sorted((config.LESSONS_DIR / course).glob("*.json"))
    saved = [lessons.load(p) for p in paths]
    rows = publish.lesson_rows(saved, {t.topic_id for t in topic_graph.topics})
    print(f"{len(rows)} of {len(saved)} lessons approved (only those are published).")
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
              "(has supabase/migrations/0003_phase6.sql been run?)", file=sys.stderr)
        return 1
    publish.PublishedLessons(config.LESSONS_DIR).save(course, rows)
    print(f"Supabase: {written} lessons written, {removed} removed.")
    return 0


def _status(course: str) -> int:
    folder = config.LESSONS_DIR / course
    paths = sorted(folder.glob("*.json")) if folder.exists() else []
    if not paths:
        print(f"No lessons yet. Run: python -m scripts.lessons generate --course {course}")
        return 1
    counts = {}
    for path in paths:
        item = lessons.load(path)
        counts[item.status] = counts.get(item.status, 0) + 1
        print(f"  {item.status:10} {item.topic_id} ({item.version}): {len(item.notes)} notes")
        for note in item.notes:
            print(f"      - {note}")
    print(", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    return 0


def _with_retries(call, sleep=time.sleep):
    """Try again after a wait when the AI service is busy (503); other errors stop at once."""
    for wait in (*config.PAPER_SPLIT_WAITS, None):
        try:
            return call()
        except LLMError as error:
            if wait is None or "503" not in str(error):
                raise
            print(f"    {error} Trying again in {wait} seconds...")
            sleep(wait)


if __name__ == "__main__":
    sys.exit(main())
