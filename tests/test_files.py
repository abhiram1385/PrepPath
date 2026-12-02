import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.files import replace_file


class ReplaceFileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "new.tmp"
        self.target = Path(folder.name) / "file.csv"
        self.source.write_text("new", encoding="utf-8")

    def test_a_file_held_for_a_moment_is_still_replaced(self):
        real_replace = os.replace
        calls = []

        def busy_twice(source, target):
            calls.append(target)
            if len(calls) <= 2:
                raise PermissionError("held by a virus scanner")
            real_replace(source, target)

        with mock.patch("os.replace", busy_twice), mock.patch("time.sleep") as sleep:
            replace_file(self.source, self.target)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "new")

    def test_a_file_held_for_long_still_fails(self):
        with (
            mock.patch("os.replace", side_effect=PermissionError) as replace,
            mock.patch("time.sleep"),
        ):
            with self.assertRaises(PermissionError):
                replace_file(self.source, self.target)
        self.assertEqual(replace.call_count, config.FILE_REPLACE_ATTEMPTS)


if __name__ == "__main__":
    unittest.main()
