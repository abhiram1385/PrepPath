"""Content checks on downloaded files: readability, scans, duplicates and flags."""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from preppath import config
from preppath.ingest import dedup, privacy
from preppath.ingest.models import (
    DOWNLOADED,
    FLAG_EMAIL,
    FLAG_GRADED,
    FLAG_ROLL_NUMBER,
    FLAG_STUDENT_NAME,
    Analysis,
    Document,
)
from preppath.ingest.store import Store
from preppath.ingest.text import ExtractedText, load_text

# Flags about what a file says about people, as opposed to whether it was read.
PERSONAL_FLAGS = {FLAG_ROLL_NUMBER, FLAG_STUDENT_NAME, FLAG_GRADED, FLAG_EMAIL}
MISSING = "missing"  # kind used when there is no local file to read


@dataclass
class AnalysisSummary:
    analysed: int  # downloaded documents checked
    unreadable: int  # includes unopened archives and missing local files
    scans: int
    exact_duplicates: int  # redundant copies, not counting the one kept
    near_duplicate_pairs: int
    flagged: int  # documents with at least one flag


def analyse_course(
    store: Store,
    course_code: str,
    data_dir: Path = config.DATA_DIR,
    cache_dir: Path = config.TEXT_CACHE_DIR,
) -> AnalysisSummary:
    """Check every downloaded document of a course and save one Analysis for each.

    Everything is worked out again on each run (only the extracted text is
    cached), so saving replaces any older result.
    """
    documents = store.documents(course_code, status=DOWNLOADED)
    contents = {d.drive_id: _read(d, data_dir, cache_dir) for d in documents}

    # A missing file must not be chosen as the copy that is kept.
    present = [d for d in documents if contents[d.drive_id].kind != MISSING]
    duplicates = dedup.exact_duplicates(present)
    # Identical copies are already reported, so only one of them is compared.
    near = dedup.near_duplicates(
        {
            d.drive_id: "\n".join(contents[d.drive_id].pages)
            for d in present
            if d.drive_id not in duplicates
        }
    )

    flags = {
        d.drive_id: set(privacy.find_flags(d.name, d.path, contents[d.drive_id]))
        for d in documents
    }
    # Identical content holds the same personal data, whatever a copy is called.
    # If one copy is flagged, a cleanly named twin must not slip through.
    personal = defaultdict(set)
    for d in documents:
        personal[d.sha256] |= flags[d.drive_id] & PERSONAL_FLAGS

    results = []
    for d in documents:
        extracted = contents[d.drive_id]
        shared = personal[d.sha256] if d.sha256 else set()
        analysis = Analysis(
            drive_id=d.drive_id,
            sha256=d.sha256 or "",
            readable=extracted.readable,
            page_count=extracted.page_count,
            is_scan=extracted.is_scan,
            duplicate_of=duplicates.get(d.drive_id),
            near_duplicates=near.get(d.drive_id, []),
            flags=sorted(flags[d.drive_id] | shared),
            error=extracted.error,
        )
        store.save_analysis(course_code, analysis)
        results.append(analysis)

    return AnalysisSummary(
        analysed=len(results),
        unreadable=sum(not a.readable for a in results),
        scans=sum(a.is_scan for a in results),
        exact_duplicates=len(duplicates),
        # Each pair is listed under both of its files.
        near_duplicate_pairs=sum(len(found) for found in near.values()) // 2,
        flagged=sum(bool(a.flags) for a in results),
    )


def _read(document: Document, data_dir: Path, cache_dir: Path) -> ExtractedText:
    path = data_dir / document.local_path if document.local_path else None
    # Look for the file first: the text cache would otherwise hide that it is gone.
    if path is None or not document.sha256 or not path.is_file():
        return ExtractedText(MISSING, False, error="local file missing")
    return load_text(path, document.sha256, cache_dir)
