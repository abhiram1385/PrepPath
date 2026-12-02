import json
import tempfile
import unittest
from pathlib import Path

from preppath.ingest.courses import load_courses, parse_folder_url
from preppath.ingest.models import FolderRef

LINK = "https://drive.google.com/drive/folders/abc_DEF-123"


class ParseFolderUrlTest(unittest.TestCase):
    def test_reads_folder_links(self):
        for url in (
            LINK,
            LINK + "?usp=sharing",
            "https://drive.google.com/drive/u/1/folders/abc_DEF-123",
            "https://drive.google.com/open?id=abc_DEF-123",
        ):
            with self.subTest(url=url):
                self.assertEqual(parse_folder_url(url), FolderRef("abc_DEF-123"))

    def test_reads_resource_key(self):
        ref = parse_folder_url(LINK + "?resourcekey=0-xyz&usp=sharing")
        self.assertEqual(ref, FolderRef("abc_DEF-123", "0-xyz"))

    def test_rejects_other_links(self):
        for url in (
            "https://example.com/drive/folders/abc",
            "https://drive.google.com/drive/folders/",
            "https://drive.google.com/drive/folders/a'b",
            "abc_DEF-123",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                parse_folder_url(url)


class LoadCoursesTest(unittest.TestCase):
    def load(self, courses):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "courses.json"
            path.write_text(json.dumps({"courses": courses}), encoding="utf-8")
            return load_courses(path)

    def entry(self, **changes):
        return {"code": "XY101", "name": "Test", "drive_folders": [LINK], **changes}

    def test_loads_a_course(self):
        course = self.load([self.entry()])["XY101"]
        self.assertEqual(course.name, "Test")
        self.assertEqual(course.folders, (FolderRef("abc_DEF-123"),))

    def test_rejects_unsafe_code_duplicates_and_empty_folders(self):
        for courses in (
            [self.entry(code="../x")],
            [self.entry(), self.entry()],
            [self.entry(drive_folders=[])],
        ):
            with self.subTest(courses=courses), self.assertRaises(ValueError):
                self.load(courses)


if __name__ == "__main__":
    unittest.main()
