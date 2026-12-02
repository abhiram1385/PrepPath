"""Copy a course's approved chunks from the local index to Qdrant Cloud (Phase 4).

Runs on the laptop, after the owner confirms the instructors' permission.
Vectors are copied, not recomputed, so the cloud index matches the local one
exactly. Afterwards the cloud holds exactly the selected chunks for the course:
chunks of files that were withdrawn or are now excluded are deleted there.

Left out unless the owner chooses otherwise:
- books (never: an instructor cannot grant permission for a publisher's book);
- scanned files (handwritten solutions and notes, most likely by students,
  and textbook pages scanned into practice problems): --include-scans;
- files with privacy flags (email address, roll number, student name, graded
  answers): --include-flagged.
"""

from dataclasses import dataclass, field

from qdrant_client import models

from preppath import config
from preppath.index import vector_index
from preppath.ingest.models import FLAG_EMAIL, FLAG_GRADED, FLAG_ROLL_NUMBER, FLAG_STUDENT_NAME

NEVER_TYPES = ("book",)
PRIVACY_FLAGS = (FLAG_EMAIL, FLAG_GRADED, FLAG_ROLL_NUMBER, FLAG_STUDENT_NAME)


@dataclass
class Selection:
    allowed: dict[str, str] = field(default_factory=dict)  # drive ID -> path
    excluded: list[tuple[str, str]] = field(default_factory=list)  # (path, reason)


@dataclass
class UploadResult:
    uploaded: int
    removed: int
    files: int


def select_files(review: dict[str, dict[str, str]], include_scans: bool = False,
                 include_flagged: bool = False) -> Selection:
    """Which approved files may go to the cloud, from the review CSV rows."""
    selection = Selection()
    for drive_id, row in sorted(review.items(), key=lambda item: item[1]["path"]):
        if row["approved"].strip().lower() != "yes":
            continue  # never indexed locally either
        flags = [f.strip() for f in row.get("flags", "").split(";") if f.strip()]
        privacy = [f for f in flags if f in PRIVACY_FLAGS]
        if row["doc_type"] in NEVER_TYPES:
            selection.excluded.append((row["path"], "book"))
        elif row.get("scan", "").strip().lower() == "yes" and not include_scans:
            selection.excluded.append((row["path"], "scanned or handwritten"))
        elif privacy and not include_flagged:
            selection.excluded.append((row["path"], "privacy flag: " + ", ".join(privacy)))
        else:
            selection.allowed[drive_id] = row["path"]
    return selection


def local_points(client, name: str, course_code: str, allowed: set[str]) -> list:
    """The course's points in the local index whose file is allowed, with vectors."""
    points, offset = [], None
    while True:
        batch, offset = client.scroll(
            name,
            scroll_filter=models.Filter(must=[models.FieldCondition(
                key="course_code", match=models.MatchValue(value=course_code))]),
            limit=256, offset=offset, with_payload=True, with_vectors=True,
        )
        points += [p for p in batch if (p.payload or {}).get("drive_id") in allowed]
        if offset is None:
            return points


def upload_course(local, cloud, name: str, course_code: str, allowed: set[str]) -> UploadResult:
    points = local_points(local, name, course_code, allowed)
    vector_index.ensure_collection(cloud, name, config.EMBEDDING_SIZE)
    cloud.create_payload_index(name, "course_code", models.PayloadSchemaType.KEYWORD)
    wanted = {str(p.id) for p in points}
    stale = sorted(set(vector_index.point_ids(cloud, name, course_code)) - wanted)
    if stale:
        cloud.delete(name, points_selector=models.PointIdsList(points=stale))
    for start in range(0, len(points), config.UPLOAD_BATCH):
        cloud.upsert(name, points=[
            models.PointStruct(id=p.id, vector=p.vector, payload=p.payload)
            for p in points[start : start + config.UPLOAD_BATCH]
        ])
    files = len({p.payload["drive_id"] for p in points})
    return UploadResult(uploaded=len(points), removed=len(stale), files=files)


def report(course_code: str, selection: Selection, result: UploadResult | None,
           include_scans: bool, include_flagged: bool) -> str:
    lines = [
        f"# Cloud index upload: {course_code}",
        "",
        "- " + ("Uploaded to Qdrant Cloud." if result else "Dry run: nothing was uploaded."),
        f"- Files allowed: {len(selection.allowed)}; left out: {len(selection.excluded)}.",
        f"- Scanned files {'included' if include_scans else 'left out'}; "
        f"files with privacy flags {'included' if include_flagged else 'left out'}.",
    ]
    if result:
        lines.append(f"- Chunks uploaded: {result.uploaded} from {result.files} files; "
                     f"removed from the cloud: {result.removed}.")
    if selection.excluded:
        lines += ["", "| Left out | Reason |", "|---|---|"]
        lines += [f"| {path.replace('|', '/')} | {reason} |" for path, reason in selection.excluded]
    return "\n".join(lines) + "\n"
