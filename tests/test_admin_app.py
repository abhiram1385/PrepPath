"""The laptop admin app lists every review page (none forgotten, none missing)."""

import unittest

from preppath.config import ROOT
from scripts import admin_app

SCRIPTS = ROOT / "scripts"


class AdminAppTest(unittest.TestCase):
    def test_every_review_page_is_listed_once(self):
        listed = [path for pages in admin_app.PAGES.values() for path, _ in pages]
        self.assertEqual(len(listed), len(set(listed)))
        review_pages = sorted(p.name for p in SCRIPTS.glob("*_app.py") if p.name != "admin_app.py")
        self.assertEqual(sorted(listed), review_pages)

    def test_titles_are_distinct(self):
        titles = [title for pages in admin_app.PAGES.values() for _, title in pages]
        self.assertEqual(len(titles), len(set(titles)))


if __name__ == "__main__":
    unittest.main()
