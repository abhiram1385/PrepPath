"""The CSV files the owner edits in Excel: the review file and the label sheet.

Both are read back before being rewritten, so nothing the owner typed is lost.
A file that cannot be read, or holds an invalid value, is left untouched and the
error names the row.
"""

import csv
import hashlib
import os
import re
import tempfile
from datetime import date
from collections.abc import Iterable, Mapping
from pathlib import Path
from urllib.parse import urlencode

from preppath import config
from preppath.files import replace_file
from preppath.ingest.models import (
    DOC_TYPES,
    DOWNLOADED,
    EXAM_TYPES,
    FLAG_EMAIL,
    FLAG_GRADED,
    FLAG_ROLL_NUMBER,
    FLAG_STUDENT_NAME,
    FLAG_UNCHECKED_SCAN,
    Analysis,
    Document,
    Label,
)
from preppath.ingest.store import Store

YES, NO = "yes", "no"
LABEL_FIELDS = ("doc_type", "exam_type", "year")
REVIEW_COLUMNS = (
    "path",
    "name",
    "drive_link",
    # The owner edits these five.
    "doc_type",
    "exam_type",
    "year",
    "approved",
    "notes",
    # The date the owner saved a decision on the review page.
    "reviewed",
    # Everything below is filled in by PrepPath.
    "change_note",
    "status",
    "flags",
    "duplicate_of",
    "near_duplicates",
    "page_count",
    "scan",
    "confidence",
    "reason",
    "predicted_doc_type",
    "predicted_exam_type",
    "predicted_year",
    "owner_edits",
    "sha256",
    "drive_id",
)
# The label sheet is blind: it must never show what the rules predicted.
SHEET_COLUMNS = (
    "path",
    "name",
    "drive_link",
    "doc_type",
    "exam_type",
    "year",
    "notes",
    "drive_id",
)
CHANGED_NOTE = "file content changed since the last review, so approved was reset to no"
MISSING_NOTE = "file is not available now, so it does not count as approved"
# Excel runs a cell as a formula if it starts with one of these.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")

# Columns added later. Older files without them are still read.
OPTIONAL_COLUMNS = ("reviewed",)
# Flags that only need the owner to look at the file before approving it.
CHECKABLE_FLAGS = (
    FLAG_ROLL_NUMBER,
    FLAG_STUDENT_NAME,
    FLAG_GRADED,
    FLAG_EMAIL,
    FLAG_UNCHECKED_SCAN,
)


class ReviewFileError(ValueError):
    """A CSV file could not be read or written. The message says what to fix."""


def write_review_csv(
    store: Store,
    course_code: str,
    path: Path,
    hand_labels: Mapping[str, Mapping[str, str]] | None = None,
) -> None:
    """Create or refresh the review file. New files start as not approved.

    hand_labels (rows of the label sheet) are filled in as the owner's own
    corrections, unless the owner already changed that field in the review file
    or approved the row. They never approve anything.
    """
    path = Path(path)
    hand_labels = hand_labels or {}
    old_rows = load_review(path) if path.exists() else {}
    documents = {d.drive_id: d for d in store.documents(course_code)}
    present = [d for d in documents.values() if d.status == DOWNLOADED]
    analyses = current_analyses(store, course_code, present)
    labels = store.labels(course_code)

    rows = []
    for document in present:
        old = old_rows.pop(document.drive_id, None)
        row = _label_columns(document, labels.get(document.drive_id), old)
        _apply_hand_label(row, hand_labels.get(document.drive_id))
        row.update(_file_columns(document, analyses.get(document.drive_id), documents))
        rows.append(row)
    # Rows left over belong to files that are missing now. Keep the owner's work;
    # the status column stops these rows from counting as approved.
    for drive_id, old in old_rows.items():
        document = documents.get(drive_id)
        status = document.status if document else "missing"
        rows.append({**old, "status": status, "change_note": MISSING_NOTE})

    rows.sort(key=lambda row: (row["path"], row["drive_id"]))
    _write_table(path, REVIEW_COLUMNS, rows)


def approved_documents(path: Path) -> dict[str, str]:
    """Drive ID -> content hash for approved files that were available.

    The caller should still check that the hash matches the local copy, because
    a file may have changed after this CSV was last written.
    """
    return {
        drive_id: row["sha256"]
        for drive_id, row in load_review(Path(path)).items()
        if row["approved"] == YES
        and row["status"].strip().lower() == DOWNLOADED
        and row["sha256"]
        and not approval_blockers(row)
    }


def approval_blockers(row: Mapping[str, str]) -> list[str]:
    """Reasons a review row may not be approved at all, in plain words."""
    blockers = []
    if row["status"].strip().lower() != DOWNLOADED:
        blockers.append("the file is not available on this laptop")
    if row["doc_type"] == "book":
        blockers.append("books stay out until the publisher's permission is confirmed")
    flags = _flag_list(row)
    if "not_checked" in flags:
        blockers.append("the privacy checks have not run on this content yet")
    others = [f for f in flags if f not in (*CHECKABLE_FLAGS, "not_checked")]
    if others:
        blockers.append(f"it is flagged {', '.join(others)}")
    return blockers


def needs_owner_check(row: Mapping[str, str]) -> bool:
    """True if a flag asks the owner to open the file before approving it."""
    return any(flag in CHECKABLE_FLAGS for flag in _flag_list(row))


def save_review_decision(
    path: Path,
    drive_id: str,
    doc_type: str,
    exam_type: str,
    year: str,
    approved: str,
    notes: str = "",
    checked: bool = False,
    today: str = "",
) -> None:
    """Save the owner's decision on one review row and keep every other row.

    Approving is refused if the row may not be approved, or if it is flagged and
    the owner has not confirmed opening and checking the file.
    """
    path = Path(path)
    rows = load_review(path)
    if drive_id not in rows:
        raise ReviewFileError(f"{path.name} has no row for this file. Nothing saved.")
    old = rows[drive_id]
    row = {
        **old,
        "doc_type": doc_type,
        "exam_type": exam_type,
        "year": year,
        "approved": approved.strip().lower(),
        "notes": notes,
    }
    number = 2 + sorted(rows).index(drive_id)  # only used in an error message
    _check_labels(path, number, row, blank_allowed=False)
    if row["year"] == "unknown":
        row["year"] = ""
    if row["approved"] not in (YES, NO):
        raise _invalid(path, number, "approved", approved, "yes or no")
    if row["approved"] == YES:
        blockers = approval_blockers(row)
        if blockers:
            raise ReviewFileError(
                "Not approved: " + "; ".join(blockers) + ". Nothing saved."
            )
        if needs_owner_check(row) and not checked:
            raise ReviewFileError(
                "Not approved: this file is flagged. Open it, check it, and tick "
                "the box to confirm. Nothing saved."
            )
    edits = set(old["owner_edits"].split())
    edits.update(f for f in LABEL_FIELDS if row[f] != old[f])
    row["owner_edits"] = " ".join(f for f in LABEL_FIELDS if f in edits)
    row["reviewed"] = today or date.today().isoformat()
    if row["change_note"] == CHANGED_NOTE:
        row["change_note"] = ""  # the owner has now looked at the new content
    rows[drive_id] = row
    ordered = sorted(rows.values(), key=lambda r: (r["path"], r["drive_id"]))
    _write_table(path, REVIEW_COLUMNS, ordered)


def _flag_list(row: Mapping[str, str]) -> list[str]:
    return [flag.strip() for flag in row["flags"].split(";") if flag.strip()]


def write_label_sheet(
    store: Store, course_code: str, path: Path, target: int = config.LABEL_TARGET
) -> int:
    """Create or top up the blind hand-labelling sheet. Returns its row count."""
    path = Path(path)
    old_rows = load_label_sheet(path) if path.exists() else {}
    typed = {
        drive_id
        for drive_id, row in old_rows.items()
        if any(row[c].strip() for c in (*LABEL_FIELDS, "notes"))
    }
    documents = {d.drive_id: d for d in store.documents(course_code)}
    present = [d for d in documents.values() if d.status == DOWNLOADED]
    # Among identical copies, keep the one already in the sheet.
    rank = {drive_id: 0 if drive_id in typed else 1 for drive_id in old_rows}
    unique = one_per_content(
        present, current_analyses(store, course_code, present), rank
    )
    candidates = {d.drive_id for d in unique}

    # Sorting by a hash gives a random-looking sample that is the same every run.
    # Files already in the sheet come first, so a re-run does not swap them out.
    others = sorted(
        candidates - typed,
        key=lambda i: (
            i not in old_rows,
            hashlib.sha256(f"{course_code}:{i}".encode()).hexdigest(),
        ),
    )
    room = max(target - len(candidates & typed), 0)
    chosen = typed | set(others[:room])  # typed rows are always kept

    rows = []
    for drive_id in chosen:
        row = dict(old_rows.get(drive_id) or dict.fromkeys(SHEET_COLUMNS, ""))
        document = documents.get(drive_id)
        if document:
            row.update(
                path=document.path,
                name=document.name,
                drive_link=drive_link(document),
                drive_id=drive_id,
            )
        rows.append(row)
    rows.sort(key=lambda row: (row["path"], row["drive_id"]))
    _write_table(path, SHEET_COLUMNS, rows)
    return len(rows)


def save_hand_label(
    path: Path,
    drive_id: str,
    doc_type: str,
    exam_type: str,
    year: str,
    notes: str = "",
) -> None:
    """Change one row of the label sheet and keep every other row as it is."""
    path = Path(path)
    rows = load_label_sheet(path)
    if drive_id not in rows:
        raise ReviewFileError(f"{path.name} has no row for this file. Nothing saved.")
    row = {
        **rows[drive_id],
        "doc_type": doc_type,
        "exam_type": exam_type,
        "year": year,
        "notes": notes,
    }
    number = 2 + sorted(rows).index(drive_id)  # only used in an error message
    _check_labels(path, number, row, blank_allowed=True)
    rows[drive_id] = row
    ordered = sorted(rows.values(), key=lambda r: (r["path"], r["drive_id"]))
    _write_table(path, SHEET_COLUMNS, ordered)


# Helpers shared with the report and the accuracy check


def current_analyses(
    store: Store, course_code: str, documents: Iterable[Document]
) -> dict[str, Analysis]:
    """Analyses that describe the content each document has now."""
    saved = store.analyses(course_code)
    return {
        d.drive_id: saved[d.drive_id]
        for d in documents
        if d.drive_id in saved and saved[d.drive_id].sha256 == d.sha256
    }


def one_per_content(
    documents: Iterable[Document],
    analyses: Mapping[str, Analysis],
    rank: Mapping[str, int] | None = None,
) -> list[Document]:
    """Drop exact duplicates, preferring the copy the analysis chose to keep."""
    rank = rank or {}

    def preference(document: Document):
        analysis = analyses.get(document.drive_id)
        is_copy = bool(analysis and analysis.duplicate_of)
        order = rank.get(document.drive_id, 2)
        return (order, is_copy, document.path, document.drive_id)

    kept = {}
    for document in sorted(documents, key=preference):
        kept.setdefault(document.sha256 or document.drive_id, document)
    return sorted(kept.values(), key=lambda d: (d.path, d.drive_id))


def drive_link(document: Document) -> str:
    query = {"id": document.drive_id}
    if document.resource_key:
        query["resourcekey"] = document.resource_key
    return "https://drive.google.com/open?" + urlencode(query)


def load_review(path: Path) -> dict[str, dict[str, str]]:
    """Rows of the review file by Drive ID, with the edited values checked."""
    rows = {}
    for number, row in _read_table(path, REVIEW_COLUMNS, OPTIONAL_COLUMNS):
        approved = row["approved"].strip().lower() or NO  # an empty cell means no
        if approved not in (YES, NO):
            raise _invalid(path, number, "approved", row["approved"], "yes or no")
        row["approved"] = approved
        _check_labels(path, number, row, blank_allowed=False)
        if row["year"] == "unknown":
            row["year"] = ""
        rows[row["drive_id"]] = row
    return rows


def load_label_sheet(path: Path) -> dict[str, dict[str, str]]:
    """Rows of the label sheet by Drive ID. A blank cell means "not filled in".

    In the year column, "unknown" says that the file's year cannot be told.
    """
    rows = {}
    for number, row in _read_table(path, SHEET_COLUMNS):
        _check_labels(path, number, row, blank_allowed=True)
        rows[row["drive_id"]] = row
    return rows


# Building review rows


def _label_columns(
    document: Document, label: Label | None, old: dict[str, str] | None
) -> dict[str, str]:
    """The labels, approval and notes of one row, keeping the owner's changes."""
    if label:
        predicted = {f: getattr(label, f) for f in LABEL_FIELDS}
        confidence, reason = f"{label.confidence:.2f}", label.reason
    else:
        predicted = {"doc_type": "unknown", "exam_type": "unknown", "year": ""}
        confidence, reason = "", "not classified yet"
    suggestion = {f"predicted_{f}": value for f, value in predicted.items()}
    suggestion.update(confidence=confidence, reason=reason)

    if old is None:
        return {
            **predicted,
            **suggestion,
            "approved": NO,
            "notes": "",
            "reviewed": "",
            "owner_edits": "",
            "change_note": "",
        }

    # A value that differs from what was predicted was typed by the owner. This
    # is remembered, so it survives even if a later prediction happens to match.
    edits = set(old["owner_edits"].split())
    for name in LABEL_FIELDS:
        before = old[f"predicted_{name}"].strip().lower()
        if old[name] != ("" if before == "unknown" and name == "year" else before):
            edits.add(name)

    # Approval belongs to the content that was reviewed.
    changed = old["sha256"] != document.sha256
    row = dict(old)
    row["owner_edits"] = " ".join(f for f in LABEL_FIELDS if f in edits)
    if changed:
        row["approved"] = NO
        row["reviewed"] = ""
    still_unreviewed = row["approved"] == NO and old["change_note"] == CHANGED_NOTE
    row["change_note"] = CHANGED_NOTE if changed or still_unreviewed else ""

    # An approved row is frozen. Otherwise untouched fields follow the rules.
    if row["approved"] != YES:
        row.update({f: v for f, v in predicted.items() if f not in edits})
        row.update(suggestion)
    return row


def _apply_hand_label(row: dict[str, str], hand: Mapping[str, str] | None) -> None:
    """Fill in the owner's hand label, field by field, as the owner's correction."""
    if not hand or row["approved"] == YES:
        return
    edits = set(row["owner_edits"].split())
    for name in LABEL_FIELDS:
        value = hand.get(name, "").strip().lower()
        if not value or name in edits:
            continue  # blank in the sheet, or already corrected in the review file
        row[name] = "" if name == "year" and value == "unknown" else value
        edits.add(name)
    row["owner_edits"] = " ".join(f for f in LABEL_FIELDS if f in edits)
    if not row["notes"].strip() and hand.get("notes", "").strip():
        row["notes"] = hand["notes"]


def _file_columns(
    document: Document,
    analysis: Analysis | None,
    documents: Mapping[str, Document],
) -> dict[str, str]:
    def path_of(drive_id: str) -> str:
        return documents[drive_id].path if drive_id in documents else drive_id

    columns = {
        "path": document.path,
        "name": document.name,
        "drive_link": drive_link(document),
        "status": document.status,
        "sha256": document.sha256 or "",
        "drive_id": document.drive_id,
        # Without a current analysis an empty flags cell would look "clean".
        "flags": "not_checked",
        "duplicate_of": "",
        "near_duplicates": "",
        "page_count": "",
        "scan": "unknown",
    }
    if analysis:
        pages = analysis.page_count
        columns.update(
            flags="; ".join(analysis.flags),
            duplicate_of=path_of(analysis.duplicate_of)
            if analysis.duplicate_of
            else "",
            near_duplicates="; ".join(
                f"{path_of(other)} ({similarity:.2f})"
                for other, similarity in analysis.near_duplicates
            ),
            page_count="" if pages is None else str(pages),
            scan=YES if analysis.is_scan else NO,
        )
    return columns


# Reading and writing CSV


def _check_labels(path: Path, number: int, row: dict, blank_allowed: bool) -> None:
    """Check the three label columns and tidy their spelling (Excel may use caps)."""
    for name, choices in (("doc_type", DOC_TYPES), ("exam_type", EXAM_TYPES)):
        value = row[name].strip().lower()
        if value not in choices and not (blank_allowed and not value):
            raise _invalid(path, number, name, row[name], ", ".join(choices))
        row[name] = value
    year = row["year"].strip().lower()
    if not re.fullmatch(r"|unknown|20[0-9]{2}", year):
        allowed = "empty, unknown, or the first year of the academic year (2025)"
        raise _invalid(path, number, "year", row["year"], allowed)
    row["year"] = year


def _invalid(path: Path, number: int, column: str, value: str, allowed: str):
    return ReviewFileError(
        f"{path.name}, row {number}: {column} is {value!r}. Allowed: {allowed}. "
        "The file was not changed."
    )


def _read_table(
    path: Path, columns: tuple[str, ...], optional: tuple[str, ...] = ()
):
    """Return (row number as Excel shows it, row) for every non-blank row.

    Optional columns may be missing from the file; they are then read as empty.
    """

    def problem(text: str) -> ReviewFileError:
        return ReviewFileError(f"{path.name}: {text} The file was not changed.")

    records = []
    try:
        # utf-8-sig removes the byte order mark that Excel expects.
        with open(path, encoding="utf-8-sig", newline="") as file:
            for record in csv.reader(file, strict=True):
                records.append(record)
    except FileNotFoundError:
        raise ReviewFileError(f"No such file: {path}") from None
    except PermissionError:
        raise problem("cannot be opened. Close it in Excel and try again.") from None
    except UnicodeDecodeError:
        raise problem(
            "is not UTF-8 text. In Excel, save it as 'CSV UTF-8'."
        ) from None
    except csv.Error as error:
        raise problem(f"row {len(records) + 1} is not valid CSV ({error}).") from None

    if not records:
        raise problem("is empty, with no header row.")
    header = [cell.strip() for cell in records[0]]
    missing = [c for c in columns if c not in header and c not in optional]
    if missing:
        raise problem(
            f"row 1 lacks the column(s) {', '.join(missing)}. "
            "It must stay comma-separated with its original headings."
        )
    if any(header.count(c) > 1 for c in columns):
        raise problem("row 1 repeats a column heading.")

    rows, seen = [], {}
    for number, record in enumerate(records[1:], start=2):
        if not any(cell.strip() for cell in record):
            continue
        # Rewriting would drop cells in columns we do not know, so stop instead.
        for index, cell in enumerate(record):
            if cell.strip() and (index >= len(header) or header[index] not in columns):
                raise problem(
                    f"row {number} has text in an extra column. Move it to notes."
                )
        row = {}
        for column in columns:
            index = header.index(column) if column in header else len(record)
            row[column] = _unescape(record[index]) if index < len(record) else ""
        drive_id = row["drive_id"]
        if not drive_id.strip():
            raise problem(f"row {number} has no drive_id.")
        if drive_id in seen:
            raise problem(f"rows {seen[drive_id]} and {number} have the same drive_id.")
        seen[drive_id] = number
        rows.append((number, row))
    return rows


def _write_table(path: Path, columns: tuple[str, ...], rows: list[dict]) -> None:
    """Write to a temporary file, then swap it in, so a crash leaves the old file."""
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(
            dir=path.parent, prefix=path.name, suffix=".tmp"
        )
        with open(handle, "w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(columns)
            for row in rows:
                writer.writerow([_escape(row[c]) for c in columns])
        replace_file(temporary, path)
    except PermissionError:
        raise ReviewFileError(
            f"Could not write {path}. If it is open in Excel, close it and run "
            "again. The old file was not changed."
        ) from None
    finally:
        if temporary and os.path.exists(temporary):
            os.remove(temporary)


def _is_formula_like(value: str) -> bool:
    return value.lstrip("' ").startswith(FORMULA_STARTS)


def _escape(value: str) -> str:
    """An apostrophe in front makes Excel show the cell as text."""
    return "'" + value if _is_formula_like(value) else value


def _unescape(value: str) -> str:
    if value.startswith("'") and _is_formula_like(value):
        return value[1:]
    return value
