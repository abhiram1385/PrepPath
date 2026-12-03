"""One command for a course, from its Drive folders to the cloud index (laptop only, Phase 9).

    python -m scripts.pipeline run --course CE361                         fetch, review, index, dry-run upload
    python -m scripts.pipeline run --course CE361 --permission-confirmed  ... and really upload
    python -m scripts.pipeline run --course CE361 --offline               do not contact Drive
    python -m scripts.pipeline run --course CE361 --from index            start at a step
    python -m scripts.pipeline status --course CE361                      where the last run stopped

Steps: fetch (Drive -> laptop, content checks, labels; as `scripts.ingest run`),
review (refresh the review file; stop until every file is reviewed on the admin
app), index (as `scripts.index run`) and upload (as `scripts.upload_index run`:
only approved files; scans and privacy-flagged files left out unless
--include-scans / --include-flagged; nothing leaves the laptop without
--permission-confirmed). CE 361's cloud index was uploaded with --include-flagged
(the owner's decision on the two course handouts flagged only for printed email
addresses): pass it again, or a real upload removes them.

A run stops at a step that fails or waits for the owner, and the next run starts
there (state in data/pipeline/<course>.json). Every problem, file by file, is in
data/reports/<course>_pipeline.md. Close the chat app first: only one program can
open the local index at a time.

Hand labels for measuring classification accuracy (Phase 1) are not part of this
command: for that, run `scripts.ingest run` and fill the label sheet before the
review file is written.
"""

import argparse
import sys
import time

from preppath import config
from preppath import course_pipeline as flow
from preppath.index import upload
from preppath.ingest import pipeline as ingest
from preppath.ingest.courses import load_courses
from preppath.ingest.models import DOWNLOADED
from preppath.ingest.review import YES, load_review
from preppath.ingest.store import Store

LEFT_OUT_BY_DESIGN = ("exact copy of another file", "only PDFs are parsed so far")
ADMIN_APP = "python -m streamlit run scripts/admin_app.py (Files: Approve files and correct labels)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath: one course from Drive to the cloud index")
    parser.add_argument("command", choices=("run", "status"))
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    parser.add_argument("--offline", action="store_true", help="fetch: only re-check files already downloaded")
    parser.add_argument("--permission-confirmed", action="store_true",
                        help="upload: really upload (otherwise a dry run)")
    parser.add_argument("--include-scans", action="store_true",
                        help="upload: also scanned and handwritten files (as scripts.upload_index)")
    parser.add_argument("--include-flagged", action="store_true",
                        help="upload: also files with privacy flags the owner checked (CE 361: the two handouts)")
    parser.add_argument("--from", dest="start", choices=flow.STEPS, help="start at this step")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        courses = load_courses(config.COURSES_FILE)
    except (OSError, ValueError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    if args.course not in courses:
        known = ", ".join(sorted(courses)) or "none"
        print(f"Unknown course {args.course!r}. Courses listed in {config.COURSES_FILE.name}: {known}.",
              file=sys.stderr)
        return 1
    if args.command == "status":
        return _status(args.course)
    files = ingest.CourseFiles(args.course, config.DATA_DIR)
    state = flow.run(args.course, steps(args, courses[args.course], files), state_file(args.course),
                     args.start, on_step=_print_step)
    path = report_file(args.course)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(flow.report(state), encoding="utf-8")
    print(f"\nReport: {path}")
    if state.complete:
        print("Every step is done.")
        return 0
    record = state.steps[state.stopped_at]
    print(f"Stopped at {state.stopped_at} ({record.status}). The next run starts there.")
    return 0 if record.status == flow.WAITING else 1


def state_file(course: str):
    return config.PIPELINE_DIR / f"{course}.json"


def report_file(course: str):
    return config.REPORTS_DIR / f"{course}_pipeline.md"


def steps(args, course, files) -> dict:
    """The four steps for this course, each a function with no arguments."""
    code = course.code

    def fetch() -> flow.StepResult:
        service = None if args.offline else _drive_service()
        with Store(files.database) as store:
            result = ingest.run(store, course, files, service)
        lines = []
        problems = []
        if result.sync is None:
            lines.append("Drive was not contacted (--offline).")
        else:
            s = result.sync
            lines.append(f"Drive: {s.downloaded} downloaded, {s.unchanged} unchanged, {s.failed} failed, "
                         f"{s.removed} no longer in Drive.")
            problems = [(p.path or p.drive_id, p.reason + (f" ({p.detail})" if p.detail else ""))
                        for p in s.problems]
        a = result.analysis
        lines.append(f"Checked {a.analysed} files: {a.exact_duplicates} duplicates, {a.near_duplicate_pairs} "
                     f"near-duplicate pairs, {a.scans} scans, {a.unreadable} unreadable, {a.flagged} flagged.")
        lines.append(f"Data report: {files.report}")
        return flow.StepResult(flow.DONE, lines, problems)

    def review() -> flow.StepResult:
        with Store(files.database) as store:
            ingest.write_review(store, code, files)
        rows = [r for r in load_review(files.review_csv).values() if r["status"] == DOWNLOADED]
        waiting = [r for r in rows if not r.get("reviewed", "").strip()]
        approved = [r for r in rows if r["approved"] == YES]
        lines = [f"{len(rows)} files: {len(rows) - len(waiting)} reviewed, {len(approved)} approved.",
                 f"Review file: {files.review_csv}"]
        if waiting:
            return flow.StepResult(flow.WAITING, lines, [(r["path"], "not reviewed yet") for r in waiting],
                                   f"review the {len(waiting)} files on the admin app: {ADMIN_APP}; "
                                   "then run this command again.")
        if not approved:
            return flow.StepResult(flow.WAITING, lines, [], f"no file is approved; approve files on {ADMIN_APP}.")
        return flow.StepResult(flow.DONE, lines)

    def index() -> flow.StepResult:
        from preppath.index import pipeline as index_pipeline
        from preppath.index.embed import FastEmbedder

        print("  loading the embedding models...", flush=True)
        embedder = FastEmbedder()
        start = time.time()

        def progress(number, total, result):
            note = f"left out: {result.skipped}" if result.skipped else f"{result.pages} pages, {result.chunks} chunks"
            print(f"  [{number}/{total}] {(time.time() - start) / 60:4.1f} min  {result.path}: {note}", flush=True)

        with Store(files.database) as store:
            summary = index_pipeline.run(store, code, files, embedder, progress=progress)
        used = summary.used
        lines = [f"Files used: {len(used)}; left out: {len(summary.skipped)}.",
                 f"Pages: {sum(f.pages for f in used)} ({sum(len(f.poor_pages) for f in used)} poorly read); "
                 f"chunks: {sum(f.chunks for f in used)}."]
        if summary.sync:
            s = summary.sync
            lines.append(f"Local index: {s.added} added, {s.removed} removed, {s.kept} unchanged.")
        problems = [(f.path, f.skipped) for f in summary.skipped
                    if not any(f.skipped.startswith(reason) for reason in LEFT_OUT_BY_DESIGN)]
        return flow.StepResult(flow.DONE, lines, problems)

    def upload_step() -> flow.StepResult:
        from scripts.upload_index import _upload

        selection = upload.select_files(load_review(files.review_csv), args.include_scans, args.include_flagged)
        lines = [f"{len(selection.allowed)} approved files may go to the cloud; {len(selection.excluded)} left out "
                 f"(scans {'included' if args.include_scans else 'left out'}, privacy-flagged files "
                 f"{'included' if args.include_flagged else 'left out'}, files not approved).",
                 "A real upload removes from the cloud any file of this course that is not allowed here."]
        result = None
        if args.permission_confirmed:
            result = _upload(code, selection, None, None)
            if result is None:
                raise RuntimeError(f"no local index for {code}; run the index step first")
            lines.append(f"Uploaded {result.uploaded} chunks from {result.files} files; "
                         f"removed {result.removed} from the cloud.")
        else:
            lines.append("Dry run: nothing was uploaded. Add --permission-confirmed to upload.")
        cloud_report = config.REPORTS_DIR / f"{code}_cloud_upload.md"
        cloud_report.parent.mkdir(parents=True, exist_ok=True)
        cloud_report.write_text(upload.report(code, selection, result, args.include_scans, args.include_flagged),
                                encoding="utf-8")
        lines.append(f"Upload report: {cloud_report}")
        return flow.StepResult(flow.DONE, lines)

    return {"fetch": fetch, "review": review, "index": index, "upload": upload_step}


def _drive_service():
    from scripts.ingest import _drive_service as service

    return service()


def _print_step(name: str, record: flow.StepRecord) -> None:
    print(f"{flow.TITLES[name]}: {record.status}")
    for line in record.summary:
        print(f"  {line}")
    if record.problems:
        print(f"  {len(record.problems)} problems (listed in the report)")
    if record.next_action:
        print(f"  Next: {record.next_action}")


def _status(course: str) -> int:
    state = flow.load_state(state_file(course))
    if state is None:
        print(f"No run yet. Run: python -m scripts.pipeline run --course {course}")
        return 0
    print(f"Last run started {state.started} at {state.first_step}.")
    for name in flow.STEPS:
        record = state.steps.get(name)
        print(f"  {name:7} {record.status if record else 'not reached'}"
              + (f" (earlier run)" if record and record.earlier else ""))
    print("Every step is done." if state.complete else f"The next run starts at {state.stopped_at}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
