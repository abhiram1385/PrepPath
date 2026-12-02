"""The local SQLite database that remembers what ingestion has already done."""

import json
import sqlite3
from collections.abc import Collection
from dataclasses import asdict, fields
from pathlib import Path

from preppath.ingest.models import (
    DOWNLOADED,
    FAILED,
    PENDING,
    REMOVED,
    Analysis,
    Document,
    Label,
    Problem,
    RemoteFile,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    course_code TEXT NOT NULL,
    drive_id TEXT NOT NULL,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    modified_time TEXT NOT NULL,
    size INTEGER,
    md5 TEXT,
    resource_key TEXT,
    status TEXT NOT NULL,
    local_path TEXT,
    sha256 TEXT,
    downloaded_md5 TEXT,
    downloaded_modified_time TEXT,
    PRIMARY KEY (course_code, drive_id)
);
CREATE TABLE IF NOT EXISTS problems (
    course_code TEXT NOT NULL,
    drive_id TEXT NOT NULL,
    path TEXT NOT NULL,
    reason TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analyses (
    course_code TEXT NOT NULL,
    drive_id TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (course_code, drive_id)
);
CREATE TABLE IF NOT EXISTS labels (
    course_code TEXT NOT NULL,
    drive_id TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (course_code, drive_id)
);
"""

DOCUMENT_COLUMNS = [f.name for f in fields(Document)]
REMOTE_COLUMNS = [f.name for f in fields(RemoteFile)]


class Store:
    """Every method commits immediately, so a stopped run loses nothing."""

    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # Documents

    def upsert_remote(self, course_code: str, remote: RemoteFile) -> Document:
        """Record what Drive reports now, keeping the download history."""
        existing = self.get_document(course_code, remote.drive_id)
        values = asdict(remote)
        if existing is None:
            document = Document(course_code=course_code, **values)
        else:
            document = Document(**{**asdict(existing), **values})
            if document.status == REMOVED:
                document.status = DOWNLOADED if document.local_path else PENDING
        self._write_document(document)
        return document

    def _write_document(self, document: Document) -> None:
        columns = ", ".join(DOCUMENT_COLUMNS)
        marks = ", ".join(f":{c}" for c in DOCUMENT_COLUMNS)
        with self._db:
            self._db.execute(
                f"INSERT OR REPLACE INTO documents ({columns}) VALUES ({marks})",
                asdict(document),
            )

    def get_document(self, course_code: str, drive_id: str) -> Document | None:
        row = self._db.execute(
            "SELECT * FROM documents WHERE course_code = ? AND drive_id = ?",
            (course_code, drive_id),
        ).fetchone()
        return Document(**dict(row)) if row else None

    def documents(self, course_code: str, status: str | None = None) -> list[Document]:
        """Documents of a course in a stable order: by path, then Drive ID."""
        query = "SELECT * FROM documents WHERE course_code = ?"
        params = [course_code]
        if status is not None:
            query += " AND status = ?"
            params.append(status)
        rows = self._db.execute(query + " ORDER BY path, drive_id", params)
        return [Document(**dict(row)) for row in rows]

    def mark_downloaded(
        self, course_code: str, drive_id: str, local_path: str, sha256: str
    ) -> None:
        with self._db:
            self._db.execute(
                "UPDATE documents SET status = ?, local_path = ?, sha256 = ?, "
                "downloaded_md5 = md5, downloaded_modified_time = modified_time "
                "WHERE course_code = ? AND drive_id = ?",
                (DOWNLOADED, local_path, sha256, course_code, drive_id),
            )

    def mark_failed(self, course_code: str, drive_id: str) -> None:
        with self._db:
            self._db.execute(
                "UPDATE documents SET status = ? "
                "WHERE course_code = ? AND drive_id = ?",
                (FAILED, course_code, drive_id),
            )

    def mark_removed(self, course_code: str, seen_ids: Collection[str]) -> int:
        """Mark documents not in seen_ids as removed. Nothing is deleted."""
        gone = [
            d.drive_id
            for d in self.documents(course_code)
            if d.drive_id not in seen_ids and d.status != REMOVED
        ]
        with self._db:
            self._db.executemany(
                "UPDATE documents SET status = ? "
                "WHERE course_code = ? AND drive_id = ?",
                [(REMOVED, course_code, drive_id) for drive_id in gone],
            )
        return len(gone)

    # Problems

    def clear_problems(self, course_code: str) -> None:
        with self._db:
            self._db.execute(
                "DELETE FROM problems WHERE course_code = ?", (course_code,)
            )

    def add_problem(self, course_code: str, problem: Problem) -> None:
        with self._db:
            self._db.execute(
                "INSERT INTO problems VALUES (?, ?, ?, ?, ?)",
                (
                    course_code,
                    problem.drive_id,
                    problem.path,
                    problem.reason,
                    problem.detail,
                ),
            )

    def problems(self, course_code: str) -> list[Problem]:
        rows = self._db.execute(
            "SELECT drive_id, path, reason, detail FROM problems "
            "WHERE course_code = ? ORDER BY path, reason",
            (course_code,),
        )
        return [Problem(**dict(row)) for row in rows]

    # Analyses and labels, stored as JSON

    def save_analysis(self, course_code: str, analysis: Analysis) -> None:
        self._save_json("analyses", course_code, analysis.drive_id, asdict(analysis))

    def analyses(self, course_code: str) -> dict[str, Analysis]:
        result = {}
        for drive_id, data in self._load_json("analyses", course_code):
            data["near_duplicates"] = [tuple(p) for p in data["near_duplicates"]]
            result[drive_id] = Analysis(**data)
        return result

    def save_label(self, course_code: str, label: Label) -> None:
        self._save_json("labels", course_code, label.drive_id, asdict(label))

    def labels(self, course_code: str) -> dict[str, Label]:
        return {
            drive_id: Label(**data)
            for drive_id, data in self._load_json("labels", course_code)
        }

    def _save_json(self, table: str, course_code: str, drive_id: str, data: dict):
        with self._db:
            self._db.execute(
                f"INSERT OR REPLACE INTO {table} VALUES (?, ?, ?)",
                (course_code, drive_id, json.dumps(data)),
            )

    def _load_json(self, table: str, course_code: str):
        rows = self._db.execute(
            f"SELECT drive_id, data FROM {table} WHERE course_code = ?",
            (course_code,),
        )
        return [(row["drive_id"], json.loads(row["data"])) for row in rows]
