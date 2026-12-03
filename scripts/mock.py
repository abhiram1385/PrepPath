"""Mock papers (laptop only, Phase 8).

    python -m scripts.mock blueprint --course CE361                 draft the blueprints from the reviewed papers
    python -m scripts.mock generate --course CE361 --exam midsem    write and solve a mock paper's questions
    python -m scripts.mock check --course CE361                     run our checks again (no LLM)
    python -m scripts.mock status --course CE361                    each question's status and notes
    python -m scripts.mock publish --course CE361 [--write]         approved papers to Supabase

`blueprint` reads the paper headers (marks, time, parts, negative marking) and
the reviewed past-paper questions; it keeps the owner's scope if the file
exists (--replace drafts it again). The owner accepts the scope on the review
page (python -m streamlit run scripts/mock_app.py) before anything is
generated. `generate` writes one call per topic, then a second call per topic
solves the questions without their answers; for an existing paper it writes only
the questions the owner marked "redo". Needs QDRANT_URL (passages are the chunks
the deployed chat can cite) and GEMINI_API_KEY. Publishing needs the laptop's
secret key and supabase/migrations/0006_phase8.sql.
"""

import argparse
import sys
import time
from dataclasses import replace

from preppath import config
from preppath.chat.llm import LLMError, load_llm
from preppath.index.chunk_store import ChunkStore
from preppath.ingest.pipeline import CourseFiles
from preppath.ingest.review import load_review
from preppath.lessons.passages import enough, rebuild, topic_passages
from preppath.mock import blueprint as plan
from preppath.mock import publish
from preppath.mock import questions as mock
from preppath.topics import papers, tagging
from scripts.topics import _cloud_chunk_ids, _reviewed_graph, questions_file, secret_client, tags_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath mock papers (laptop only)")
    parser.add_argument("command", choices=("blueprint", "generate", "check", "status", "publish"))
    parser.add_argument("--course", required=True)
    parser.add_argument("--exam", choices=config.MOCK_EXAMS, help="generate: which exam")
    parser.add_argument("--number", type=int, default=1, help="generate: the paper's number (default 1)")
    parser.add_argument("--replace", action="store_true",
                        help="blueprint: draft the scope again; generate: write the whole paper again")
    parser.add_argument("--write", action="store_true",
                        help="publish: write to Supabase (without it, only show what would be written)")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.command == "blueprint":
            return _blueprint(args)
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


def _blueprint(args) -> int:
    course = args.course
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    found = papers.load_papers(load_review(CourseFiles(course).review_csv), config.PARSED_DIR)
    headers = [plan.header(p) for p in found if not p.scanned]
    observed = plan.observed(papers.load_questions(questions_file(course), topic_graph))
    # topics with material to write from: those that got practice questions (Phase 7)
    folder = config.PRACTICE_DIR / course
    available = [t.topic_id for t in topic_graph.topics if (folder / f"{t.topic_id}.json").exists()]
    path = plan.setup_file(course)
    earlier = plan.load_setup(path) if path.exists() and not args.replace else None
    scope = earlier.scope if earlier else plan.draft_scope(topic_graph, observed)
    setup = plan.MockSetup(course, headers, observed, scope, available, {}, bool(earlier and earlier.reviewed))
    setup = setup.rebuilt(topic_graph)
    plan.save_setup(setup, path)
    for header in headers:
        print(f"  {header.label}: {header.marks or '?'} marks, {header.minutes or '?'} min"
              + (", negative marking" if header.negative else "")
              + (", more than one option may be correct" if header.multiple else ""))
    for exam, blueprint in setup.blueprints.items():
        print(f"{exam}: {blueprint.marks:g} marks, {blueprint.minutes} min, {len(blueprint.slots)} questions"
              + "".join(f"\n  {s.name}: {s.marks:g} marks, {s.minutes} min (follows {s.template})"
                        for s in blueprint.sections)
              + (f"\n  warning: {blueprint.warning}" if blueprint.warning else "")
              + "".join(f"\n  note: {n}" for n in blueprint.notes))
    print(f"Saved {path}. " + ("The owner's scope is kept." if setup.reviewed else
                               "Review the scope: python -m streamlit run scripts/mock_app.py"))
    return 0


def _generate(args) -> int:
    course, exam = args.course, args.exam
    if exam is None:
        print("Say which exam: --exam midsem or --exam endsem.", file=sys.stderr)
        return 1
    topic_graph = _reviewed_graph(course)
    if topic_graph is None:
        return 1
    path = plan.setup_file(course)
    if not path.exists():
        print(f"No blueprint yet. Run: python -m scripts.mock blueprint --course {course}", file=sys.stderr)
        return 1
    setup = plan.load_setup(path)
    if not setup.reviewed:
        print("Accept the scope on the review page first: python -m streamlit run scripts/mock_app.py",
              file=sys.stderr)
        return 1
    blueprint = setup.blueprints[exam]
    if not blueprint.slots:
        print(f"The {exam} blueprint has no questions: {blueprint.warning}", file=sys.stderr)
        return 1
    paper_id = f"{course}-{exam}-{args.number}"
    paper_path = mock.paper_file(course, paper_id)
    earlier = mock.load(paper_path) if paper_path.exists() and not args.replace else None
    if earlier and not any(q["status"] == mock.REDO for q in earlier.questions):
        print(f"{paper_id} exists and has no question marked redo. Use --replace to write it all again.")
        return 0
    if earlier:
        blueprint = plan.Blueprint(**{**earlier.blueprint,
                                      "sections": [plan.Section(**s) for s in earlier.blueprint["sections"]],
                                      "slots": [plan.Slot(**s) for s in earlier.blueprint["slots"]]})
    config.load_env()
    llm = load_llm()
    llm = Patient(llm) if llm is not None else None
    if llm is None:
        print("Mock papers need Gemini: LLM_ALLOWED in config.py and GEMINI_API_KEY in .env.", file=sys.stderr)
        return 1
    citable = _cloud_chunk_ids(course)
    if citable is None:
        return 1
    tags = tagging.load_tags(tags_file(course))
    with ChunkStore(CourseFiles(course).database) as store:
        chunks = store.chunks(course)
    texts = {c.chunk_id: c.text for c in chunks}
    passages = {}
    for topic_id in {s.topic_id for s in blueprint.slots}:
        if earlier and topic_id in earlier.passages:
            passages[topic_id] = rebuild(earlier.passages[topic_id], texts)
        else:
            found = topic_passages(topic_id, tags, chunks, citable)
            passages[topic_id] = found if enough(found) else []
    title = f"Mock {exam} {args.number}"
    redo = {q["question_id"] for q in earlier.questions if q["status"] == mock.REDO} if earlier else set()
    print(f"Writing {paper_id} ({len(blueprint.slots) if not earlier else len(redo)} questions) with {llm.model}...")
    paper = mock.generate(blueprint, paper_id, title, topic_graph.by_id(), passages, llm, earlier)
    mock.save(paper, paper_path)  # the writing is kept even if a solve call fails
    fresh = [q for q in paper.questions if q["solver"] is None]
    for topic_id in sorted({q["topic_id"] for q in fresh}):
        group = [q for q in fresh if q["topic_id"] == topic_id]
        solved = mock.solve(group, passages[topic_id], llm)
        for q in group:
            q["solver"] = solved.get(q["question_id"], {}) if q["kind"] != plan.THEORY else {}
        print(f"  solved   {topic_id} ({len(mock.solvable(group))} questions)")
        mock.save(paper, paper_path)
    paper = _with_notes(paper, texts)
    mock.save(paper, paper_path)
    flagged = sum(bool(q["notes"]) for q in paper.questions)
    print(f"{len(paper.questions)} questions, {flagged} with notes"
          + "".join(f"; {n}" for n in paper.notes)
          + f". Saved {paper_path}. Review: python -m streamlit run scripts/mock_app.py")
    return 0


class Patient:
    """The LLM, with each call tried again after a wait when the service is busy (503)
    or the free per-minute limit is used up (429), so one busy reply never repeats the
    calls that already worked."""

    def __init__(self, llm, sleep=time.sleep):
        self.llm, self.model, self.sleep = llm, llm.model, sleep

    def complete_json(self, *args, **kwargs):
        for wait in (*config.MOCK_RETRY_WAITS, None):
            try:
                return self.llm.complete_json(*args, **kwargs)
            except LLMError as error:
                busy = "503" in str(error) or "free limit" in str(error)
                if wait is None or not busy:
                    raise
                print(f"    {error} Trying again in {wait} seconds...")
                self.sleep(wait)


def _with_notes(paper: mock.MockPaper, texts: dict[str, str]) -> mock.MockPaper:
    """Every question's notes again: our checks, then where the independent solver disagrees."""
    slots = {s["slot_id"]: plan.Slot(**s) for s in paper.blueprint["slots"]}
    checked = []
    for q in paper.questions:
        found = rebuild(paper.passages.get(q["topic_id"], []), texts)
        notes = mock.check(q, slots[q["slot_id"]], found)
        if q.get("solver") is not None:
            notes += mock.agreement(q, q["solver"])
        checked.append({**q, "notes": notes})
    return replace(paper, questions=checked)


def _papers(course: str) -> list:
    folder = config.MOCK_DIR / course
    paths = sorted(p for p in folder.glob(f"{course}-*.json")) if folder.exists() else []
    if not paths:
        print(f"No mock papers yet. Run: python -m scripts.mock generate --course {course} --exam midsem")
    return paths


def _check(course: str) -> int:
    paths = _papers(course)
    if not paths:
        return 1
    with ChunkStore(CourseFiles(course).database) as store:
        texts = {c.chunk_id: c.text for c in store.chunks(course)}
    for path in paths:
        paper = mock.load(path)
        changed = _with_notes(paper, texts)
        if changed != paper:
            mock.save(changed, path)
        passed = sum(not q["notes"] for q in changed.questions)
        print(f"  {paper.paper_id}: {passed} of {len(changed.questions)} questions pass every check "
              "and agree with the independent solver")
    return 0


def _status(course: str) -> int:
    paths = _papers(course)
    if not paths:
        return 1
    for path in paths:
        paper = mock.load(path)
        problems = publish.ready(paper)
        print(f"{paper.paper_id}: " + ("ready to publish" if not problems else "; ".join(problems)))
        for q in paper.questions:
            print(f"    {q['status']:10} {q['question_id']} ({q['kind']}, {q['marks']:g} marks, {q['topic_id']})"
                  + "".join(f"\n        - {note}" for note in q["notes"]))
    return 0


def _publish(course: str, write: bool) -> int:
    paths = _papers(course)
    rows = []
    for path in paths:
        paper = mock.load(path)
        problems = publish.ready(paper)
        if problems:
            print(f"  not published  {paper.paper_id}: {'; '.join(problems)}")
            continue
        rows.append(publish.paper_row(paper))
        print(f"  ready          {paper.paper_id}: {len(paper.questions)} questions")
    if not write:
        print("Nothing written. Add --write to write these papers to Supabase.")
        return 0
    client = secret_client()
    if client is None:
        return 1
    try:
        written, removed = publish.publish(client, course, rows)
    except Exception as error:  # postgrest's APIError and network errors; never holds the key
        print(f"Stopped: Supabase refused the write: {getattr(error, 'message', error)} "
              "(has supabase/migrations/0006_phase8.sql been run?)", file=sys.stderr)
        return 1
    publish.PublishedMocks(config.MOCK_DIR).save(course, rows)
    print(f"Supabase: {written} mock papers written, {removed} removed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
