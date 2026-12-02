"""Copy a course's approved chunks to Qdrant Cloud (laptop only, Phase 4).

    python -m scripts.upload_index run --course CE361                         dry run
    python -m scripts.upload_index run --course CE361 --permission-confirmed  upload

Without --permission-confirmed nothing leaves the laptop: the command only
reports which files would be uploaded. Pass it only after the instructors'
permission is confirmed (docs/evidence.md). Scanned or handwritten files and
files with privacy flags stay out unless --include-scans / --include-flagged.

Needs QDRANT_URL and QDRANT_API_KEY in .env, and the local index from
`python -m scripts.index run`. Close the chat app first: only one program can
open the local index at a time.
"""

import argparse
import os
import sys

from preppath import config
from preppath.index import upload, vector_index
from preppath.ingest.courses import load_courses
from preppath.ingest.pipeline import CourseFiles
from preppath.ingest.review import ReviewFileError, load_review


def main(argv: list[str] | None = None, local=None, cloud=None) -> int:
    parser = argparse.ArgumentParser(description="PrepPath cloud upload (laptop only)")
    parser.add_argument("command", choices=("run",))
    parser.add_argument("--course", required=True, help="course code, e.g. CE361")
    parser.add_argument("--permission-confirmed", action="store_true",
                        help="the instructors' permission is confirmed: really upload")
    parser.add_argument("--include-scans", action="store_true",
                        help="also upload scanned and handwritten files")
    parser.add_argument("--include-flagged", action="store_true",
                        help="also upload files with privacy flags")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return _run(args, local, cloud)
    except (ReviewFileError, OSError, ValueError, RuntimeError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


def _run(args, local, cloud) -> int:
    courses = load_courses(config.COURSES_FILE)
    if args.course not in courses:
        print(f"Unknown course {args.course!r}.", file=sys.stderr)
        return 1
    files = CourseFiles(args.course, config.DATA_DIR)
    if not files.review_csv.exists():
        print("No review file yet; finish docs/ingestion.md first.", file=sys.stderr)
        return 1
    selection = upload.select_files(load_review(files.review_csv),
                                    args.include_scans, args.include_flagged)
    print(f"{len(selection.allowed)} files allowed, {len(selection.excluded)} left out.")
    for path, reason in selection.excluded:
        print(f"  left out: {path} ({reason})")

    result = None
    if args.permission_confirmed:
        result = _upload(args.course, selection, local, cloud)
        if result is None:
            return 1
        print(f"Uploaded {result.uploaded} chunks from {result.files} files; "
              f"removed {result.removed} from the cloud.")
    else:
        print("Dry run: nothing was uploaded. Add --permission-confirmed to upload.")

    report = files.data_dir / config.REPORTS_DIR.name / f"{args.course}_cloud_upload.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(upload.report(args.course, selection, result, args.include_scans,
                                    args.include_flagged), encoding="utf-8")
    print(f"Report: {report}")
    return 0


def _upload(course, selection, local, cloud):
    name = vector_index.collection_name(config.EMBEDDING_MODEL, config.SPARSE_MODEL)
    opened = []
    try:
        if cloud is None:
            config.load_env()
            settings = config.require_settings("search")
            cloud = vector_index.open_cloud(settings["QDRANT_URL"], settings["QDRANT_API_KEY"])
            opened.append(cloud)
        if local is None:
            local = vector_index.open_local()
            opened.append(local)
        if not local.collection_exists(name):
            print(f"No local index. Run: python -m scripts.index run --course {course}",
                  file=sys.stderr)
            return None
        return upload.upload_course(local, cloud, name, course, set(selection.allowed))
    finally:
        for client in opened:
            client.close()


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main())
