"""Bring a course's Drive material to this laptop and prepare it for review.

    python -m scripts.ingest run --course CE361        fetch, check, report
    python -m scripts.ingest run --course CE361 --offline    skip Google Drive
    python -m scripts.ingest review --course CE361     write the review CSV
    python -m scripts.ingest accuracy --course CE361   score against hand labels
"""

import argparse
import sys
from pathlib import Path

from google.auth.exceptions import GoogleAuthError

from preppath import config
from preppath.ingest import pipeline
from preppath.ingest.courses import load_courses
from preppath.ingest.drive_client import build_service
from preppath.ingest.store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath ingestion (laptop only)")
    parser.add_argument("command", choices=("run", "review", "accuracy"))
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="with run: only re-check files that are already downloaded",
    )
    args = parser.parse_args(argv)
    try:
        return _execute(args)
    except config.MissingSettingsError as error:
        return _fail(str(error))
    except GoogleAuthError as error:
        return _fail(
            f"Google sign-in failed ({type(error).__name__}). Check your connection. "
            f"If it keeps failing, delete {config.DRIVE_TOKEN_FILE} and run again."
        )
    except (OSError, ValueError) as error:  # missing files, bad CSV or course list
        return _fail(str(error))


def _execute(args: argparse.Namespace) -> int:
    courses = load_courses(config.COURSES_FILE)
    if args.course not in courses:
        known = ", ".join(sorted(courses)) or "none"
        return _fail(f"Unknown course {args.course!r}. Courses listed: {known}.")
    course = courses[args.course]
    files = pipeline.CourseFiles(course.code)

    with Store(files.database) as store:
        if args.command == "run":
            service = None if args.offline else _drive_service()
            _print_run(pipeline.run(store, course, files, service), files)
        elif args.command == "review":
            prefilled = pipeline.write_review(store, course.code, files)
            print(f"Review file: {files.review_csv}")
            if prefilled:
                print(f"{prefilled} file(s) prefilled with your hand labels.")
            print("Correct the labels, set approved to yes or no, and save as CSV.")
        else:
            result = pipeline.measure_accuracy(store, course.code, files)
            print(f"Files compared: {result.labelled} (target {result.target})")
            for name, score in result.fields.items():
                if score.accuracy is not None:
                    print(f"  {name}: {score.accuracy:.1%} of {score.total}")
            print(f"Details: {files.accuracy_report}")
    return 0


def _drive_service():
    config.load_env()
    client = Path(config.require_settings("drive")["GOOGLE_OAUTH_CLIENT_FILE"])
    if not client.is_absolute():
        client = config.ROOT / client
    return build_service(client)


def _print_run(result: pipeline.RunResult, files: pipeline.CourseFiles) -> None:
    if result.sync is None:
        print("Drive was not contacted (--offline).")
    else:
        s = result.sync
        print(
            f"Drive: {s.downloaded} downloaded, {s.unchanged} unchanged, "
            f"{s.failed} failed, {s.removed} removed, {len(s.problems)} problem(s)."
        )
    a = result.analysis
    print(
        f"Checked {a.analysed} file(s): {a.exact_duplicates} duplicate(s), "
        f"{a.near_duplicate_pairs} near-duplicate pair(s), {a.scans} scan(s), "
        f"{a.unreadable} unreadable, {a.flagged} flagged."
    )
    print(f"Data report: {files.report}")
    print(f"Hand-label sheet ({result.sheet_rows} files): {files.label_sheet}")
    print(
        "Fill in the label sheet BEFORE running the review command, "
        "because the review file shows the predictions."
    )


def _fail(message: str) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
