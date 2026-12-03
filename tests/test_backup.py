"""Backup and restore (Phase 9): the logic, and the command with stand-ins for
pg_dump and psql. The real tools and databases are used only by the owner's run."""

import json
import os
import re
import subprocess
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from preppath import backup, config
from scripts import backup as command

LIVE = "postgresql://postgres.liveref123:p%40ss%20word@aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres"
COPY = "postgresql://postgres.copyref456:other-pw@aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres"
DUMP = """--
-- PostgreSQL database dump
--
SET statement_timeout = 0;

COPY auth.users (instance_id, id, email) FROM stdin;
\\N\t1\ta@iitk.ac.in
\\N\t2\tb@iitk.ac.in
\\.

COPY public.students (user_id, username, created_at) FROM stdin;
1\ta\t2026-12-03
\\.

COPY public.admins (user_id, added_at) FROM stdin;
\\.

SELECT pg_catalog.setval('public.reports_id_seq', 3, true);
"""


class LogicTest(unittest.TestCase):
    def test_password_leaves_the_connection_string(self):
        url, password = backup.split_url(LIVE)
        self.assertEqual(password, "p@ss word")
        self.assertNotIn("p%40ss", url)
        self.assertEqual(url, "postgresql://postgres.liveref123@aws-1-ap-northeast-1.pooler.supabase.com:5432/postgres")
        with self.assertRaises(backup.BackupError):
            backup.split_url("https://example.supabase.co")

    def test_project_ref_from_pooler_and_direct_connections(self):
        self.assertEqual(backup.project_ref(LIVE), "liveref123")
        self.assertEqual(backup.project_ref("postgresql://postgres:pw@db.abcxyz.supabase.co:5432/postgres"), "abcxyz")
        self.assertEqual(backup.project_ref("postgresql://postgres:pw@localhost:5432/postgres"), "")

    def test_dump_is_data_only_for_public_and_the_logins(self):
        cmd = backup.dump_command("pg_dump", "postgresql://u@h/postgres", Path("out.sql"))
        self.assertIn("--data-only", cmd)
        self.assertEqual([c for c in cmd if c.startswith("--table=")],
                         ["--table=public.*", "--table=auth.users", "--table=auth.identities"])
        self.assertFalse(any("p@ss" in c or "word" in c for c in cmd))

    def test_row_counts_from_the_dump(self):
        self.assertEqual(backup.row_counts(DUMP), {"auth.users": 2, "public.students": 1, "public.admins": 0})

    def test_count_query_quotes_names_and_parses(self):
        query = backup.count_query(["public.students", "auth.users"])
        self.assertEqual(query, "select 'auth.users' as t, count(*) from \"auth\".\"users\" union all "
                                "select 'public.students' as t, count(*) from \"public\".\"students\";")
        with self.assertRaises(backup.BackupError):
            backup.quote_table("students; drop table x")
        self.assertEqual(backup.parse_counts("auth.users|2\npublic.students|1\n"),
                         {"auth.users": 2, "public.students": 1})
        self.assertEqual(backup.compare({"a.b": 2, "a.c": 1}, {"a.b": 2}), ["a.c: 1 in the backup, none restored"])

    def test_migrations_in_order(self):
        names = [f.name for f in backup.migration_files(config.ROOT / "supabase" / "migrations")]
        self.assertEqual(names, sorted(names))
        self.assertEqual(names[0], "0001_phase4.sql")
        self.assertIn("0008_phase9_monitoring.sql", names)

    def test_tools_are_found_in_the_windows_install_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            for version in ("17", "19"):
                bin_dir = Path(folder) / "PostgreSQL" / version / "bin"
                bin_dir.mkdir(parents=True)
                (bin_dir / "pg_dump.exe").write_text("")
            with mock.patch.object(backup.shutil, "which", lambda name: None):
                found = backup.find_tool("pg_dump", (str(Path(folder) / "PostgreSQL" / "*" / "bin"),))
                self.assertIn(os.path.join("PostgreSQL", "19"), found)
                with self.assertRaises(backup.BackupError):
                    backup.find_tool("psql", (str(Path(folder) / "PostgreSQL" / "*" / "bin"),))


class FakeTools:
    """Stands in for pg_dump and psql: records each run and its password."""

    def __init__(self, restored=None, fail=False):
        self.runs, self.restored, self.fail = [], restored, fail

    def __call__(self, cmd, env, **kwargs):
        self.runs.append((cmd, env.get("PGPASSWORD")))
        if self.fail:
            return types.SimpleNamespace(returncode=1, stdout="", stderr=f"connection failed for {env['PGPASSWORD']}")
        out = next((c.split("=", 1)[1] for c in cmd if c.startswith("--file=")), None)
        if "pg_dump" in cmd[0] and out:
            Path(out).write_text(DUMP, encoding="utf-8")
        stdout = ""
        if any(c.startswith("--command=select") for c in cmd):
            counts = self.restored or {"auth.users": 2, "public.students": 1, "public.admins": 0}
            stdout = "".join(f"{t}|{n}\n" for t, n in counts.items())
        return types.SimpleNamespace(returncode=0, stdout=stdout, stderr="")


class CommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for target, name, value in ((config, "BACKUP_DIR", self.root / "backups"),
                                    (config, "load_env", lambda *a, **k: None),
                                    (backup, "find_tool", lambda name, *a: name)):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        environment = mock.patch.dict(os.environ, {"SUPABASE_DB_URL": LIVE, "SUPABASE_COPY_DB_URL": COPY})
        environment.start()
        self.addCleanup(environment.stop)

    def backed_up(self, tools):
        with mock.patch.object(command.subprocess, "run", tools):
            self.assertEqual(command.main(["run"]), 0)
        (folder,) = (self.root / "backups").iterdir()
        return folder

    def test_backup_writes_the_dump_and_counts_and_keeps_the_password_off_the_command_line(self):
        tools = FakeTools()
        folder = self.backed_up(tools)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["tables"], {"auth.users": 2, "public.students": 1, "public.admins": 0})
        self.assertEqual(manifest["project"], "liveref123")
        ((cmd, password),) = tools.runs
        self.assertEqual(password, "p@ss word")
        self.assertFalse(any("p%40ss" in c or "p@ss" in c for c in cmd))

    def test_restore_runs_migrations_then_data_and_checks_counts(self):
        folder = self.backed_up(FakeTools())
        tools = FakeTools()
        with mock.patch.object(command.subprocess, "run", tools):
            self.assertEqual(command.main(["restore", "--from", str(folder)], ask=lambda prompt: "copyref456"), 0)
        files = [next(c for c in cmd if c.startswith("--file=")) for cmd, _ in tools.runs if any(
            c.startswith("--file=") for c in cmd)]
        migrations = [f for f in files if "migrations" in f]
        self.assertEqual(len(migrations), len(backup.migration_files(config.ROOT / "supabase" / "migrations")))
        self.assertTrue(files[-1].endswith("data.sql"))  # the data after every migration
        data_run = next(cmd for cmd, _ in tools.runs if cmd[-1].endswith("data.sql"))
        self.assertIn("--command=SET session_replication_role = replica", data_run)
        self.assertTrue(all(password == "other-pw" for _, password in tools.runs))

    def test_restore_reports_missing_rows(self):
        folder = self.backed_up(FakeTools())
        with mock.patch.object(command.subprocess, "run", FakeTools(restored={"auth.users": 2})):
            self.assertEqual(command.main(["restore", "--from", str(folder)], ask=lambda prompt: "copyref456"), 1)

    def test_restore_never_touches_the_live_project(self):
        folder = self.backed_up(FakeTools())
        tools = FakeTools()
        with mock.patch.dict(os.environ, {"SUPABASE_COPY_DB_URL": LIVE}), \
                mock.patch.object(command.subprocess, "run", tools):
            self.assertEqual(command.main(["restore", "--from", str(folder)], ask=lambda prompt: "liveref123"), 1)
        self.assertEqual(tools.runs, [])

    def test_restore_needs_the_copy_ref_typed(self):
        folder = self.backed_up(FakeTools())
        tools = FakeTools()
        with mock.patch.object(command.subprocess, "run", tools):
            self.assertEqual(command.main(["restore", "--from", str(folder)], ask=lambda prompt: "yes"), 1)
        self.assertEqual(tools.runs, [])

    def test_a_failure_never_prints_the_password(self):
        with mock.patch.object(command.subprocess, "run", FakeTools(fail=True)), \
                mock.patch("sys.stderr") as stderr:
            self.assertEqual(command.main(["run"]), 1)
        printed = "".join(str(c.args[0]) for c in stderr.write.call_args_list)
        self.assertIn("***", printed)
        self.assertNotIn("p@ss word", printed)

    def test_missing_settings_are_named(self):
        with mock.patch.dict(os.environ, {"SUPABASE_DB_URL": ""}):
            self.assertEqual(command.main(["run"]), 1)


class LaptopOnlyTest(unittest.TestCase):
    def test_app_code_never_reads_the_database_password(self):
        files = [config.ROOT / "streamlit_app.py", *(config.ROOT / "app").rglob("*.py"),
                 *(config.ROOT / "preppath").rglob("*.py")]
        pattern = re.compile(r"SUPABASE_(COPY_)?DB_URL|require_settings\(\s*[\"'](backup|restore)")
        offenders = [f.relative_to(config.ROOT).as_posix() for f in files
                     if f.name != "config.py" and pattern.search(f.read_text(encoding="utf-8"))]
        self.assertEqual(offenders, [])

    def test_backups_are_never_committed(self):
        ignored = subprocess.run(["git", "check-ignore", "-q", str(config.BACKUP_DIR / "x" / "data.sql")],
                                 cwd=config.ROOT)
        self.assertEqual(ignored.returncode, 0)


if __name__ == "__main__":
    unittest.main()
