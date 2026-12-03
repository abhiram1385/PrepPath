"""Backup and restore of the Supabase database (Phase 9, laptop only).

Supabase's free plan keeps no backups the owner can download, so the laptop
makes them with PostgreSQL's own tools (pg_dump, psql):

- backup: the data of every table in `public` (students, study data, topics,
  questions, mocks, reports, errors, admins) and of `auth.users` and
  `auth.identities` (the logins), as one plain SQL file. The tables themselves
  are not dumped: our migrations (supabase/migrations) make them, and Supabase
  manages the rest of its own schemas.
- restore: into an empty copy project, never the live one: run the migrations,
  load the data with triggers off (`session_replication_role = replica`, as
  Supabase's own restore guide does), then compare row counts with the backup.

A backup holds student data and password hashes: it stays in data/backups/,
which Git ignores. The database password is passed to the tools through the
environment (PGPASSWORD), never on the command line, and never printed.
"""

import glob
import re
import shutil
from pathlib import Path
from urllib.parse import unquote, urlsplit, urlunsplit

TABLES = ("public.*", "auth.users", "auth.identities")  # pg_dump -t patterns
COPY_LINE = re.compile(r"^COPY (\S+?) \(")
END_OF_COPY = "\\."
TOOL_FOLDERS = ("C:/Program Files/PostgreSQL/*/bin",)  # where the Windows installer puts them


class BackupError(RuntimeError):
    """A backup or restore cannot go on; the message is safe to print."""


def split_url(url: str) -> tuple[str, str]:
    """The connection string without its password, and the password."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("postgresql", "postgres") or not parts.hostname:
        raise BackupError("The connection string must look like postgresql://user:password@host:port/postgres "
                          "(Supabase: Connect → Session pooler).")
    password = unquote(parts.password or "")
    user = parts.username or ""
    netloc = f"{user}@{parts.hostname}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, "")), password


def project_ref(url: str) -> str:
    """The Supabase project a connection string points to ('' if it cannot tell).

    Session pooler: user postgres.<ref> at *.pooler.supabase.com; direct
    connection: host db.<ref>.supabase.co.
    """
    parts = urlsplit(url.strip())
    user, host = unquote(parts.username or ""), (parts.hostname or "").lower()
    if user.startswith("postgres.") and len(user) > len("postgres."):
        return user.split(".", 1)[1].lower()
    match = re.fullmatch(r"db\.([a-z0-9]+)\.supabase\.co", host)
    return match.group(1) if match else ""


def find_tool(name: str, folders=TOOL_FOLDERS) -> str:
    """pg_dump or psql: on the PATH, else the newest PostgreSQL install."""
    found = shutil.which(name)
    if found:
        return found
    candidates = []
    for folder in folders:
        candidates += glob.glob(str(Path(folder) / f"{name}.exe")) + glob.glob(str(Path(folder) / name))

    def version(path):
        number = re.search(r"PostgreSQL[\\/](\d+)", path)
        return int(number.group(1)) if number else 0

    if not candidates:
        raise BackupError(f"{name} was not found. Install PostgreSQL's command line tools "
                          "(docs/deploy.md, section 14).")
    return max(candidates, key=version)


def dump_command(pg_dump: str, url: str, out_file: Path) -> list[str]:
    """pg_dump of the data only, for the tables in TABLES, as plain SQL."""
    command = [pg_dump, "--data-only", "--no-owner", "--no-privileges", "--format=plain",
               f"--file={out_file}", f"--dbname={url}"]
    for pattern in TABLES:
        command.append(f"--table={pattern}")
    return command


def psql_command(psql: str, url: str, *args: str) -> list[str]:
    return [psql, "--no-psqlrc", "--set=ON_ERROR_STOP=1", f"--dbname={url}", *args]


def migration_files(folder: Path) -> list[Path]:
    """The migrations in the order they were written (0001, 0002, ...)."""
    files = sorted(Path(folder).glob("[0-9][0-9][0-9][0-9]_*.sql"))
    if not files:
        raise BackupError(f"No migrations in {folder}.")
    return files


def row_counts(dump: str) -> dict[str, int]:
    """Rows per table in a plain pg_dump file (its COPY blocks)."""
    counts, table = {}, None
    for line in dump.splitlines():
        if table is None:
            match = COPY_LINE.match(line)
            if match:
                table = match.group(1)
                counts[table] = 0
        elif line == END_OF_COPY:
            table = None
        else:
            counts[table] += 1
    return counts


def quote_table(name: str) -> str:
    """schema.table as quoted SQL identifiers (names come from pg_dump's own output)."""
    parts = name.split(".")
    if len(parts) != 2:
        raise BackupError(f"Unexpected table name in the backup: {name!r}")
    return ".".join(p if re.fullmatch(r'"(?:[^"]|"")+"', p) else '"' + p.replace('"', '""') + '"'
                    for p in parts)


def count_query(tables) -> str:
    """One SQL query that returns `table|rows` for each table."""
    parts = [f"select '{t.replace(chr(39), chr(39) * 2)}' as t, count(*) from {quote_table(t)}"
             for t in sorted(tables)]
    return " union all ".join(parts) + ";"


def parse_counts(output: str) -> dict[str, int]:
    """psql -At output of count_query."""
    counts = {}
    for line in output.splitlines():
        if "|" in line:
            table, rows = line.rsplit("|", 1)
            counts[table] = int(rows)
    return counts


def compare(expected: dict[str, int], found: dict[str, int]) -> list[str]:
    """Tables whose row counts differ, as lines for the report."""
    return [f"{table}: {rows} in the backup, {found.get(table, 'none')} restored"
            for table, rows in sorted(expected.items()) if found.get(table) != rows]
