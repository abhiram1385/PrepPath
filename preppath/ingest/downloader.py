"""Copying new and changed Drive files to this laptop."""

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from google.auth.exceptions import RefreshError
from googleapiclient.http import MediaIoBaseDownload

from preppath import config
from preppath.ingest.courses import CODE_PATTERN, ID_PATTERN
from preppath.ingest.drive_client import (
    add_resource_key,
    describe_error,
    problem_reason,
)
from preppath.ingest.models import CrawlResult, Problem, RemoteFile
from preppath.ingest.store import Store

SUFFIX_PATTERN = re.compile(r"[a-z0-9]{1,8}")  # what may follow the last dot
# For these types Drive's MIME type is more reliable than the name, which may
# have no extension or something like "Lecture 3. Runoff".
OFFICE = "application/vnd.openxmlformats-officedocument."
MIME_SUFFIXES = {
    "application/pdf": ".pdf",
    OFFICE + "wordprocessingml.document": ".docx",
    OFFICE + "presentationml.presentation": ".pptx",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


@dataclass
class SyncSummary:
    downloaded: int = 0
    unchanged: int = 0
    failed: int = 0  # files that should have been fetched but were not
    removed: int = 0  # newly marked as no longer in Drive
    problems: list[Problem] = field(default_factory=list)  # from crawl and download


class _Rejected(Exception):
    """A file we will not keep, with the reason to record."""

    def __init__(self, reason: str, detail: str):
        super().__init__(reason, detail)
        self.reason = reason
        self.detail = detail


def sync(
    service,
    store: Store,
    course_code: str,
    crawl: CrawlResult,
    data_dir: Path = config.DATA_DIR,
) -> SyncSummary:
    """Bring the local copies and the database up to date with a crawl."""
    if not CODE_PATTERN.fullmatch(course_code):  # it becomes a folder name
        raise ValueError(f"Unsafe course code: {course_code!r}")
    data_dir = Path(data_dir)
    summary = SyncSummary()

    def report(problem: Problem) -> None:
        store.add_problem(course_code, problem)
        summary.problems.append(problem)

    store.clear_problems(course_code)  # only the latest run's problems are kept
    for problem in crawl.problems:
        report(problem)

    for remote in crawl.files:
        document = store.upsert_remote(course_code, remote)
        if document.is_current() and (data_dir / document.local_path).is_file():
            summary.unchanged += 1
            continue
        try:
            local_path, sha256 = _download(service, remote, course_code, data_dir)
        except RefreshError:
            raise  # the sign-in stopped working, so every other file would fail too
        except Exception as error:  # one file's failure must not stop the others
            store.mark_failed(course_code, remote.drive_id)
            summary.failed += 1
            report(_failure(remote, error))
        else:
            store.mark_downloaded(course_code, remote.drive_id, local_path, sha256)
            summary.downloaded += 1

    # After a partial listing, a file we did not see may well still be in Drive.
    if crawl.complete:
        present = {f.drive_id for f in crawl.files}
        present |= {p.drive_id for p in crawl.problems}  # there, but not usable
        summary.removed = store.mark_removed(course_code, present)
    return summary


def _download(
    service, remote: RemoteFile, course_code: str, data_dir: Path
) -> tuple[str, str]:
    """Fetch one file. Returns its path inside data_dir and its SHA-256."""
    # The ID becomes a file name, so it must not contain path characters.
    if not ID_PATTERN.fullmatch(remote.drive_id):
        raise _Rejected("unsafe_id", "the Drive ID cannot be used as a file name")
    if remote.size is not None and remote.size > config.DRIVE_MAX_FILE_BYTES:
        raise _Rejected("too_large", f"{remote.size} bytes")
    local_path = f"raw/{course_code}/{remote.drive_id}{_suffix(remote)}"
    target = data_dir / local_path
    target.parent.mkdir(parents=True, exist_ok=True)
    # Written under another name first, so a half-downloaded file never looks
    # finished and an older good copy survives a failure.
    part = target.with_name(target.name + ".part")
    try:
        _fetch(service, remote, part)
        if remote.md5 and _file_hash(part, "md5") != remote.md5:
            raise _Rejected(
                "checksum_mismatch", "the content differs from what Drive listed"
            )
        sha256 = _file_hash(part, "sha256")
        os.replace(part, target)
    finally:
        # The part file is still there only if something failed or was interrupted.
        part.unlink(missing_ok=True)
    return local_path, sha256


def _fetch(service, remote: RemoteFile, destination: Path) -> None:
    """Write a file's content, or a Google Doc's export, in chunks."""
    if remote.mime_type in config.DRIVE_EXPORTS:
        export_type, _ = config.DRIVE_EXPORTS[remote.mime_type]
        request = service.files().export_media(
            fileId=remote.drive_id, mimeType=export_type
        )
    else:
        # acknowledgeAbuse is never set: files Drive flags as harmful stay there.
        request = service.files().get_media(
            fileId=remote.drive_id, supportsAllDrives=True
        )
    # Must come before MediaIoBaseDownload, which copies the headers.
    add_resource_key(request, remote.drive_id, remote.resource_key)
    with destination.open("wb") as output:
        download = MediaIoBaseDownload(
            output, request, chunksize=config.DRIVE_CHUNK_BYTES
        )
        done = False
        while not done:
            _, done = download.next_chunk(num_retries=config.DRIVE_RETRIES)


def _suffix(remote: RemoteFile) -> str:
    """The extension of the local file, such as ".pdf", or "" if there is none."""
    if remote.mime_type in config.DRIVE_EXPORTS:
        return config.DRIVE_EXPORTS[remote.mime_type][1]
    if remote.mime_type in MIME_SUFFIXES:
        return MIME_SUFFIXES[remote.mime_type]
    _, dot, extension = remote.name.rpartition(".")
    extension = extension.strip().lower()
    # Anything unusual is dropped, as the name was typed by someone else.
    return f".{extension}" if dot and SUFFIX_PATTERN.fullmatch(extension) else ""


def _file_hash(path: Path, algorithm: str) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, algorithm).hexdigest()


def _failure(remote: RemoteFile, error: Exception) -> Problem:
    if isinstance(error, _Rejected):
        reason, detail = error.reason, error.detail
    else:
        reason, detail = problem_reason(error), describe_error(error)
        if reason == "request_failed":
            reason = "download_failed"
    return Problem(remote.drive_id, remote.path, reason, detail)
