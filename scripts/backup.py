"""Back up the Supabase database to the laptop, and test a restore (Phase 9).

    python -m scripts.backup tools      which pg_dump and psql are used
    python -m scripts.backup run        back up the live project to data/backups/<time>/
    python -m scripts.backup restore --from data/backups/<time>
                                        restore that backup into the empty copy project

Needs PostgreSQL's command line tools (pg_dump, psql; docs/deploy.md, section
14) and in .env: SUPABASE_DB_URL (the live project) and, for restore,
SUPABASE_COPY_DB_URL (a second, empty project). Restore refuses the live
project. A backup holds student data and password hashes: keep it on this
laptop; data/ is never committed.
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from preppath import backup, config

DUMP_FILE, MANIFEST = "data.sql", "manifest.json"


def main(argv: list[str] | None = None, ask=input) -> int:
    parser = argparse.ArgumentParser(description="PrepPath: back up and restore the Supabase database")
    parser.add_argument("command", choices=("tools", "run", "restore"))
    parser.add_argument("--from", dest="source", help="restore: the backup folder")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    config.load_env()
    try:
        if args.command == "tools":
            return tools()
        if args.command == "run":
            return run_backup(config.require_settings("backup")["SUPABASE_DB_URL"])
        if not args.source:
            raise backup.BackupError("Name the backup to restore: --from data/backups/<time>")
        settings = config.require_settings("restore")
        return restore(Path(args.source), settings["SUPABASE_COPY_DB_URL"], settings["SUPABASE_DB_URL"], ask)
    except (backup.BackupError, config.MissingSettingsError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1


def tools() -> int:
    for name in ("pg_dump", "psql"):
        path = backup.find_tool(name)
        print(f"{name}: {path}\n  {_run([path, '--version'], '').strip()}")
    print("pg_dump must be the same major version as the Supabase database or newer "
          "(Supabase: Settings → Infrastructure).")
    return 0


def run_backup(live_url: str) -> int:
    url, password = backup.split_url(live_url)
    folder = config.BACKUP_DIR / datetime.now(timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    folder.mkdir(parents=True, exist_ok=False)
    dump = folder / DUMP_FILE
    print(f"Backing up project {backup.project_ref(live_url) or '(unknown)'} to {folder} ...", flush=True)
    _run(backup.dump_command(backup.find_tool("pg_dump"), url, dump), password)
    counts = backup.row_counts(dump.read_text(encoding="utf-8"))
    if not counts:
        raise backup.BackupError(f"The backup in {dump} has no tables: check the connection string.")
    manifest = {"created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "project": backup.project_ref(live_url), "tables": counts,
                "migrations": [f.name for f in backup.migration_files(config.ROOT / "supabase" / "migrations")]}
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for table, rows in sorted(counts.items()):
        print(f"  {table}: {rows} rows")
    print(f"Saved {dump} ({dump.stat().st_size / 1024:.0f} KB). It holds student data and password hashes: "
          "keep it on this laptop.")
    return 0


def restore(folder: Path, copy_url: str, live_url: str, ask=input) -> int:
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    dump = folder / DUMP_FILE
    copy_ref, live_ref = backup.project_ref(copy_url), backup.project_ref(live_url)
    if not copy_ref or copy_ref == live_ref or copy_url.strip() == live_url.strip():
        raise backup.BackupError("SUPABASE_COPY_DB_URL must be a different, empty Supabase project, "
                                 "never the live one.")
    typed = ask(f"Restore the backup of {manifest['created']} into the copy project {copy_ref}? "
                f"Type its project ref to go on: ").strip()
    if typed != copy_ref:
        print("Nothing restored.")
        return 1
    url, password = backup.split_url(copy_url)
    psql = backup.find_tool("psql")
    for migration in backup.migration_files(config.ROOT / "supabase" / "migrations"):
        print(f"  schema: {migration.name}", flush=True)
        _run(backup.psql_command(psql, url, "--single-transaction", f"--file={migration}"), password)
    print("  data ...", flush=True)
    _run(backup.psql_command(psql, url, "--single-transaction", "--quiet",
                             "--command=SET session_replication_role = replica", f"--file={dump}"), password)
    found = backup.parse_counts(_run(backup.psql_command(
        psql, url, "--no-align", "--tuples-only", f"--command={backup.count_query(manifest['tables'])}"), password))
    differences = backup.compare(manifest["tables"], found)
    for table, rows in sorted(manifest["tables"].items()):
        print(f"  {table}: {found.get(table, 'none')} of {rows} rows")
    if differences:
        print("Restore incomplete:\n  " + "\n  ".join(differences))
        return 1
    print(f"Restored: every table of the backup has the same rows in project {copy_ref}.")
    return 0


def _run(command: list[str], password: str) -> str:
    """Runs pg_dump or psql with the password in its environment only."""
    environment = {**os.environ, "PGPASSWORD": password} if password else dict(os.environ)
    try:
        done = subprocess.run(command, env=environment, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=config.BACKUP_TIMEOUT_SECONDS)
    except FileNotFoundError as error:
        raise backup.BackupError(f"{command[0]} could not be started.") from error
    except subprocess.TimeoutExpired as error:
        raise backup.BackupError(f"{Path(command[0]).name} took longer than "
                                 f"{config.BACKUP_TIMEOUT_SECONDS // 60} minutes.") from error
    if done.returncode != 0:
        message = (done.stderr or done.stdout).strip().replace(password, "***") if password else done.stderr.strip()
        raise backup.BackupError(f"{Path(command[0]).name} failed: {message[-800:]}")
    return done.stdout


if __name__ == "__main__":
    sys.exit(main())
