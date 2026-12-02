"""Chunks kept in the local SQLite database, for inspection and for re-indexing.

The search index holds the same chunks, but only one process can open the local
Qdrant folder, so pages that show chunks read them from here.
"""

import json
import sqlite3
from pathlib import Path

from preppath.index.models import Chunk

SCHEMA = """
create table if not exists chunks (
    chunk_id text primary key,
    course_code text not null,
    drive_id text not null,
    page integer not null,
    position integer not null,
    data text not null
);
create index if not exists chunks_by_file on chunks (course_code, drive_id, position);
"""


class ChunkStore:
    def __init__(self, path: Path | str):
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "ChunkStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def replace_course(self, course_code: str, chunks: list[Chunk]) -> None:
        """The course's chunks become exactly these, in one transaction."""
        with self.db:
            self.db.execute("delete from chunks where course_code = ?", (course_code,))
            self.db.executemany(
                "insert into chunks values (?, ?, ?, ?, ?, ?)",
                [
                    (
                        c.chunk_id,
                        c.course_code,
                        c.drive_id,
                        c.page,
                        c.position,
                        json.dumps(c.payload(), ensure_ascii=False),
                    )
                    for c in chunks
                ],
            )

    def chunks(self, course_code: str, drive_id: str | None = None) -> list[Chunk]:
        query = "select chunk_id, data from chunks where course_code = ?"
        args: tuple = (course_code,)
        if drive_id is not None:
            query += " and drive_id = ?"
            args += (drive_id,)
        query += " order by drive_id, position"
        return [
            Chunk(chunk_id=chunk_id, **json.loads(data))
            for chunk_id, data in self.db.execute(query, args)
        ]
