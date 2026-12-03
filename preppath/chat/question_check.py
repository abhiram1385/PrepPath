"""The owner's check of the evaluation question files (laptop only, Phase 9f).

Two files per course, in data/eval/:

- <course>_questions.csv: retrieval questions and the pages that answer them;
- <course>_answer_questions.csv: answerable questions (pages, key points) and
  unanswerable ones.

Each row gets a `check` column: "ok" (the owner agrees), "fix" (something is
wrong; the owner's note says what) or "drop" (leave it out). Empty means not
checked yet. Dropped rows are skipped by the evaluation; the report says how
many questions the owner checked. Every change is written to the file at once.
"""

import csv
from pathlib import Path

from preppath import config
from preppath.files import replace_file

CHECK, OWNER_NOTE = "check", "owner_note"
OK, FIX, DROP = "ok", "fix", "drop"
CHECKS = (OK, FIX, DROP)
RETRIEVAL, ANSWER = "retrieval", "answer"
OWN_WORDS = "own words, added by the owner"


class CheckFileError(ValueError):
    """A question file is missing or cannot be changed."""


def question_files(course_code: str, data_dir: Path | None = None) -> dict[str, Path]:
    folder = Path(data_dir or config.DATA_DIR) / config.EVAL_DIR.name
    return {RETRIEVAL: folder / f"{course_code}_questions.csv",
            ANSWER: folder / f"{course_code}_answer_questions.csv"}


def check_of(row: dict) -> str:
    """The row's check, or "" when it is not checked yet (unknown words count as not checked)."""
    value = (row.get(CHECK) or "").strip().lower()
    return value if value in CHECKS else ""


def load_rows(path: Path) -> tuple[list[str], list[dict]]:
    """The header (with the check columns added) and the non-empty rows."""
    path = Path(path)
    if not path.is_file():
        raise CheckFileError(f"No question file at {path}.")
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        header = [name for name in (reader.fieldnames or []) if name]
        rows = [{k: (v or "") for k, v in row.items() if k}
                for row in reader if any((v or "").strip() for k, v in row.items() if k)]
    for column in (CHECK, OWNER_NOTE):
        if column not in header:
            header.append(column)
    for row in rows:
        for column in header:
            row.setdefault(column, "")
    return header, rows


def save_rows(path: Path, header: list[str], rows: list[dict]) -> None:
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    with open(temporary, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    try:
        replace_file(temporary, path)
    except PermissionError:
        temporary.unlink(missing_ok=True)
        raise CheckFileError(f"{path.name} could not be saved. If it is open in Excel, close it "
                             "and try again.") from None


def set_check(path: Path, question: str, check: str, note: str = "") -> None:
    """Record the owner's check of the row with this question text (read fresh from the file)."""
    if check not in CHECKS and check != "":
        raise CheckFileError(f"check must be one of {', '.join(CHECKS)}")
    if check == FIX and not note.strip():
        raise CheckFileError("Say what to fix in the note.")
    header, rows = load_rows(path)
    found = [row for row in rows if row["question"].strip() == question.strip()]
    if not found:
        raise CheckFileError(f"The question is no longer in {Path(path).name}; reload the page.")
    for row in found:
        row[CHECK], row[OWNER_NOTE] = check, note.strip()
    save_rows(path, header, rows)


def add_question(path: Path, values: dict) -> None:
    """Add a question in the owner's own words, already checked."""
    header, rows = load_rows(path)
    text = (values.get("question") or "").strip()
    if not text:
        raise CheckFileError("The question is empty.")
    if any(row["question"].strip().lower() == text.lower() for row in rows):
        raise CheckFileError("This question is already in the file.")
    row = {column: "" for column in header}
    row.update({k: str(v).strip() for k, v in values.items() if k in header})
    row[CHECK] = OK
    rows.append(row)
    save_rows(path, header, rows)


def counts(rows: list[dict]) -> dict[str, int]:
    """How many rows have each check, and how many are not checked yet ("")."""
    result = {check: 0 for check in ("", *CHECKS)}
    for row in rows:
        result[check_of(row)] += 1
    return result
