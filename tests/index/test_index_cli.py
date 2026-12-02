"""The index command's checks before any parsing starts."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from scripts import index


class IndexCommandTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name)
        courses = data / "courses.json"
        link = "https://drive.google.com/drive/folders/abc"
        courses.write_text(
            json.dumps({"courses": [{"code": "C1", "name": "X", "drive_folders": [link]}]}),
            encoding="utf-8",
        )
        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", data)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_command(self, *args):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), contextlib.redirect_stdout(io.StringIO()):
            code = index.main(list(args))
        return code, errors.getvalue()

    def test_unknown_course(self):
        code, errors = self.run_command("run", "--course", "XX", "--no-index")
        self.assertEqual(code, 1)
        self.assertIn("Courses listed: C1", errors)

    def test_review_file_must_exist(self):
        code, errors = self.run_command("run", "--course", "C1", "--no-index")
        self.assertEqual(code, 1)
        self.assertIn("scripts.ingest review --course C1", errors)


if __name__ == "__main__":
    unittest.main()
