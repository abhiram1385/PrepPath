"""Draft and check a course's topic graph (laptop only, Phase 5).

    python -m scripts.topics draft --course CE361            draft with Gemini
    python -m scripts.topics draft --course CE361 --replace  draft again, replacing the file
    python -m scripts.topics check --course CE361            list problems and the study order
    python -m scripts.topics tag --course CE361              tag every chunk with its topics
    python -m scripts.topics tag --course CE361 --no-cloud   ...without updating Qdrant Cloud
    python -m scripts.topics tag --course CE361 --reuse-scores   choose again from saved scores
    python -m scripts.topics papers --course CE361           split typed past papers into questions
    python -m scripts.topics weights --course CE361          each topic's share of past-exam marks
    python -m scripts.topics coverage --course CE361         covered, partial or missing per topic
    python -m scripts.topics publish --course CE361          show what would go to Supabase
    python -m scripts.topics publish --course CE361 --write  write reviewed topics and questions

The draft reads the indexed chunks (run scripts.index first) and sends the
newest handout's text (emails removed) and the lecture headings to Gemini. The
graph is written to data/topics/<course>.json; review it with
    python -m streamlit run scripts/topics_app.py
Tagging needs a reviewed graph. It writes data/topics/<course>_tags.json, the
topic_ids of each chunk in the local index (close the chat app first: only one
program can open it) and in Qdrant Cloud, and a spot-check sheet in data/eval/.
Splitting papers also needs a reviewed graph. It writes data/topics/<course>_questions.csv
for the owner to correct in Excel; check then validates it.
"""

import argparse
import sys
import time
from collections import defaultdict

from preppath import config
from preppath.chat.llm import LLMError, load_llm
from preppath.index.chunk_store import ChunkStore
from preppath.ingest.pipeline import CourseFiles
from preppath.ingest.review import load_review
from preppath.topics import coverage, draft, graph, papers, publish, tagging, weights


def topics_file(course: str):
    return config.TOPICS_DIR / f"{course}.json"


def tags_file(course: str):
    return config.TOPICS_DIR / f"{course}_tags.json"


def questions_file(course: str):
    return config.TOPICS_DIR / f"{course}_questions.csv"


def spot_check_file(course: str):
    return config.EVAL_DIR / f"{course}_topic_tags.csv"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath topic graph (laptop only)")
    parser.add_argument("command", choices=("draft", "check", "tag", "papers", "weights", "coverage", "publish"))
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    parser.add_argument("--replace", action="store_true",
                        help="draft or split again even if the file exists (the owner's edits are lost)")
    parser.add_argument("--no-cloud", action="store_true", help="tag: leave Qdrant Cloud as it is")
    parser.add_argument("--write", action="store_true",
                        help="publish: really write to Supabase (without it, only show what would change)")
    parser.add_argument("--reuse-scores", action="store_true",
                        help="tag: choose topics again from the saved scores (after changing a setting)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "draft":
            return _draft(args)
        if args.command == "tag":
            return _tag(args)
        if args.command == "papers":
            return _papers(args)
        if args.command == "weights":
            return _weights(args.course)
        if args.command == "coverage":
            return _coverage(args.course)
        if args.command == "publish":
            return _publish(args.course, args.write)
        return _check(args.course)
    except (LLMError, OSError, ValueError, config.MissingSettingsError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


def _draft(args) -> int:
    path = topics_file(args.course)
    if path.exists() and not args.replace:
        print(f"{path} exists and may hold your review. Use --replace to draft again.",
              file=sys.stderr)
        return 1
    config.load_env()
    llm = load_llm()
    if llm is None:
        print("Drafting needs Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.",
              file=sys.stderr)
        return 1
    with ChunkStore(CourseFiles(args.course).database) as store:
        chunks = store.chunks(args.course)
    handouts = _handouts(chunks)
    print(f"Sending the syllabus ({len(handouts)} handout(s) found, newest used) and the "
          f"headings of {len(draft.lecture_outline(chunks))} lecture files to {llm.model}...")
    result = draft.draft(args.course, chunks, handouts, llm)
    graph.save(result, path, allow_problems=True)
    print(f"Drafted {len(result.topics)} topics in {len({t.unit for t in result.topics})} units: {path}")
    _print_findings(result)
    print("Next: python -m streamlit run scripts/topics_app.py")
    return 0


def _check(course: str) -> int:
    path = topics_file(course)
    if not path.exists():
        print(f"No topic file yet. Run: python -m scripts.topics draft --course {course}",
              file=sys.stderr)
        return 1
    result = graph.load(path)
    reviewed = sum(t.reviewed for t in result.topics)
    print(f"{len(result.topics)} topics, {reviewed} reviewed. {result.source}")
    clean = _print_findings(result)
    checked = tagging.spot_check_result(spot_check_file(course))
    if checked:
        right, partly, judged = checked
        print(f"Chunk tags, owner's spot-check: {right} of {judged} right, {partly} partly right.")
    if questions_file(course).exists():
        questions = papers.load_questions(questions_file(course), result)  # stops on a bad row
        flagged = sum(bool(q.notes) for q in questions)
        print(f"Questions: {len(questions)}, {sum(q.reviewed for q in questions)} reviewed, "
              f"{flagged} with notes from the checks.")
    return 0 if clean else 1


def _reviewed_graph(course: str) -> graph.TopicGraph | None:
    """The course's topic graph if it is reviewed and has no problems; else says why."""
    path = topics_file(course)
    if not path.exists():
        print(f"No topic file yet. Run: python -m scripts.topics draft --course {course}",
              file=sys.stderr)
        return None
    topic_graph = graph.load(path)
    found = graph.problems(topic_graph)
    waiting = [t.name for t in topic_graph.topics if not t.reviewed]
    if found or waiting:
        print("Review the topic graph first (python -m streamlit run scripts/topics_app.py): "
              + " ".join(found) + (f" Not reviewed: {', '.join(waiting)}." if waiting else ""),
              file=sys.stderr)
        return None
    return topic_graph


def _papers(args) -> int:
    course = args.course
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    path = questions_file(course)
    if path.exists() and not args.replace:
        print(f"{path} exists and may hold your corrections. Use --replace to split again.",
              file=sys.stderr)
        return 1
    config.load_env()
    llm = load_llm()
    if llm is None:
        print("Splitting needs Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.",
              file=sys.stderr)
        return 1
    found = papers.load_papers(load_review(CourseFiles(course).review_csv), config.PARSED_DIR)
    questions = []
    for paper in found:
        if paper.scanned:
            print(f"  {paper.label}: scanned or handwritten, not split")
            continue
        print(f"  {paper.label}: sending {len(paper.pages)} pages to {llm.model}...")
        split, paper_notes = _split_with_retries(paper, topic_graph, llm)
        marks = sum(q.marks or 0 for q in split)
        flagged = sum(bool(q.notes) for q in split)
        print(f"    {len(split)} questions, {marks:g} marks, {flagged} with notes")
        for note in paper_notes:
            print(f"    NOTE: {note}")
        questions.extend(split)
    papers.save_questions(questions, path)
    print(f"Wrote {len(questions)} questions: {path}")
    print("Correct them in Excel (see docs/topics.md), then: "
          f"python -m scripts.topics check --course {course}")
    return 0


def _weights(course: str) -> int:
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    if not questions_file(course).exists():
        print(f"No questions yet. Run: python -m scripts.topics papers --course {course}",
              file=sys.stderr)
        return 1
    questions = papers.load_questions(questions_file(course), topic_graph)
    report = weights.pyq_weights(questions, topic_graph)
    print(f"{report.questions} questions from {report.papers} papers, {report.total_marks:g} marks "
          f"({report.reviewed} of them reviewed by the owner); {report.left_out} left out "
          f"(no marks or no topic). Blended with {config.PYQ_BLEND_PAPERS} papers' worth of equal shares.")
    if report.reviewed < report.questions:
        print("Not all questions are reviewed yet: these weights are a draft.")
    names = topic_graph.by_id()
    print(" weight    raw   marks  questions  papers  topic")
    for w in sorted(report.weights, key=lambda w: w.weight, reverse=True):
        print(f"{w.weight:6.1%} {w.raw_share:6.1%} {w.marks:7.4g} {w.questions:10} {w.papers:7}  "
              f"{names[w.topic_id].name}")
    return 0


def _coverage(course: str) -> int:
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    if not tags_file(course).exists():
        print(f"No chunk tags yet. Run: python -m scripts.topics tag --course {course}", file=sys.stderr)
        return 1
    with ChunkStore(CourseFiles(course).database) as store:
        chunks = store.chunks(course)
    citable = _cloud_chunk_ids(course)
    if citable is None:
        return 1
    found = coverage.topic_coverage(tagging.load_tags(tags_file(course)), chunks, topic_graph, citable)
    weight = {}
    if questions_file(course).exists():
        report = weights.pyq_weights(papers.load_questions(questions_file(course), topic_graph), topic_graph)
        weight = {w.topic_id: f"{w.weight:6.1%}" for w in report.weights}
    names = topic_graph.by_id()
    print(f"Counting chunks the chat can cite ({len(citable)} in Qdrant Cloud); "
          f"covered = at least {config.COVERAGE_COVERED_CHUNKS} slide or note chunks.")
    print("status    pyq     topic: evidence")
    for c in found:
        print(f"{c.status:8}  {weight.get(c.topic_id, '     -')}  {names[c.topic_id].name}: {c.reason()}")
    totals = {s: sum(c.status == s for c in found) for s in (coverage.COVERED, coverage.PARTIAL, coverage.MISSING)}
    print(", ".join(f"{n} {s}" for s, n in totals.items()))
    return 0


def _publish(course: str, write: bool) -> int:
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    for path, command in ((tags_file(course), "tag"), (questions_file(course), "papers")):
        if not path.exists():
            print(f"Missing {path.name}. Run: python -m scripts.topics {command} --course {course}",
                  file=sys.stderr)
            return 1
    questions = papers.load_questions(questions_file(course), topic_graph)
    reviewed = [q for q in questions if q.reviewed]
    report = weights.pyq_weights(reviewed, topic_graph)  # reviewed questions only
    citable = _cloud_chunk_ids(course)
    if citable is None:
        return 1
    with ChunkStore(CourseFiles(course).database) as store:
        chunks = store.chunks(course)
    found = coverage.topic_coverage(tagging.load_tags(tags_file(course)), chunks, topic_graph, citable)
    topic_rows = publish.topic_rows(topic_graph, report, found)
    question_rows = publish.question_rows(course, questions)
    print(f"{len(topic_rows)} reviewed topics; {len(question_rows)} of {len(questions)} questions "
          f"reviewed; PYQ weights from {report.papers} papers.")
    if len(question_rows) < len(questions):
        print("Questions not marked reviewed stay on the laptop (data/topics/"
              f"{questions_file(course).name}).")
    if not write:
        print("Nothing written. Add --write to write these rows to Supabase.")
        return 0
    client = secret_client()
    if client is None:
        return 1
    try:
        result = publish.publish(client, course, topic_rows, question_rows)
    except Exception as error:  # postgrest's APIError and network errors; never holds the key
        print(f"Stopped: Supabase refused the write: {getattr(error, 'message', error)} "
              "(has supabase/migrations/0002_phase5.sql been run?)", file=sys.stderr)
        return 1
    publish.PublishedCopy(config.TOPICS_DIR).save(course, topic_rows, question_rows)
    print(f"Supabase: {result.topics_written} topics written, {result.topics_removed} removed; "
          f"{result.questions_written} questions written, {result.questions_removed} removed.")
    return 0


def secret_client():
    """A Supabase client with the laptop's secret key (bypasses row-level security),
    or None after saying what is wrong. Only laptop scripts call this."""
    config.load_env()
    settings = config.require_settings("publish")
    if not settings["SUPABASE_SECRET_KEY"].startswith("sb_secret_"):
        print("SUPABASE_SECRET_KEY in .env is not a secret key (it should start with sb_secret_).",
              file=sys.stderr)
        return None
    from supabase import create_client

    return create_client(settings["SUPABASE_URL"], settings["SUPABASE_SECRET_KEY"])


def _cloud_chunk_ids(course: str) -> set[str] | None:
    """IDs of the course's chunks in Qdrant Cloud: what the deployed chat can cite."""
    import os

    from preppath.index import vector_index

    config.load_env()
    if not os.environ.get("QDRANT_URL"):
        print("Coverage counts what the deployed chat can cite: set QDRANT_URL and QDRANT_API_KEY in .env.",
              file=sys.stderr)
        return None
    name = vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL)
    cloud = vector_index.open_cloud(os.environ["QDRANT_URL"], os.environ["QDRANT_API_KEY"])
    try:
        return set(vector_index.point_ids(cloud, name, course))
    finally:
        cloud.close()


def _split_with_retries(paper, topic_graph, llm, sleep=time.sleep):
    """Try again after a wait when the AI service is busy; other errors stop at once."""
    for wait in (*config.PAPER_SPLIT_WAITS, None):
        try:
            return papers.split_paper(paper, topic_graph, llm)
        except LLMError as error:
            if wait is None or "503" not in str(error):
                raise
            print(f"    {error} Trying again in {wait} seconds...")
            sleep(wait)


def _tag(args) -> int:
    course = args.course
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    with ChunkStore(CourseFiles(course).database) as store:
        chunks = store.chunks(course)
    if not chunks:
        print(f"No chunks for {course}. Run: python -m scripts.index run --course {course}",
              file=sys.stderr)
        return 1
    if args.reuse_scores:
        tags = tagging.load_tags(tags_file(course))
        same_chunks = {t.chunk_id for t in tags} == {c.chunk_id for c in chunks}
        same_topics = all(set(t.scores) == set(topic_graph.by_id()) for t in tags)
        if not (same_chunks and same_topics):
            print("The saved scores are for other chunks or topics. Run tag without --reuse-scores.",
                  file=sys.stderr)
            return 1
        tags = tagging.retag(tags)
    else:
        from preppath.chat.search import Reranker

        print(f"Scoring {len(chunks)} chunks against {len(topic_graph.topics)} topics "
              "(10 to 15 minutes on this laptop)...")
        tags = tagging.score_chunks(chunks, topic_graph, Reranker())
    tagging.save_tags(tags, tags_file(course))
    for line in tagging.summary(tags, chunks, topic_graph):
        print("  " + line)
    sample = tagging.write_spot_check(tags, chunks, topic_graph, spot_check_file(course))
    if sample:
        print(f"Spot-check sheet with {sample} chunks: {spot_check_file(course)}")
    _write_payloads(course, {t.chunk_id: t.topic_ids for t in tags}, args.no_cloud)
    return 0


def _write_payloads(course: str, topic_ids: dict[str, list[str]], no_cloud: bool) -> None:
    import os

    from preppath.index import vector_index

    name = vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL)
    try:
        client = vector_index.open_local()
    except RuntimeError as error:  # another program has the local index open
        print(f"Local index not updated: {error} Close the chat app and run tag again.",
              file=sys.stderr)
    else:
        try:
            updated = vector_index.set_topic_ids(client, name, course, topic_ids)
        finally:
            client.close()
        print(f"Local index: topic_ids set on {updated} chunks.")
    config.load_env()
    if no_cloud or not os.environ.get("QDRANT_URL"):
        print("Qdrant Cloud not updated" + (" (--no-cloud)." if no_cloud else ": no QDRANT_URL."))
        return
    cloud = vector_index.open_cloud(os.environ["QDRANT_URL"], os.environ["QDRANT_API_KEY"])
    try:
        updated = vector_index.set_topic_ids(cloud, name, course, topic_ids)
    finally:
        cloud.close()
    print(f"Qdrant Cloud: topic_ids set on {updated} chunks.")


def _print_findings(result: graph.TopicGraph) -> bool:
    """Print notes, problems and the study order; True when there are no problems."""
    for note in result.notes:
        print(f"  note: {note}")
    found = graph.problems(result)
    for problem in found:
        print(f"  PROBLEM: {problem}")
    if not found:
        names = result.by_id()
        print("Study order: " + " | ".join(names[t].name for t in graph.study_order(result)))
    return not found


def _handouts(chunks) -> list[tuple[str, str]]:
    """(year, text) of each indexed handout, its chunks joined in order."""
    parts, years = defaultdict(list), {}
    for chunk in sorted(chunks, key=lambda c: (c.path, c.position)):
        if chunk.doc_type in config.TOPIC_SYLLABUS_TYPES:
            parts[chunk.path].append(chunk.text)
            years[chunk.path] = chunk.year
    return [(years[path], "\n".join(texts)) for path, texts in parts.items()]


if __name__ == "__main__":
    sys.exit(main())
