import unittest
from unittest import mock

from google.auth.exceptions import RefreshError

from preppath import config
from preppath.ingest.crawler import crawl
from preppath.ingest.models import FolderRef
from tests.ingest import fake_drive as fake
from tests.ingest.fake_drive import FakeDrive

HEADER = "X-Goog-Drive-Resource-Keys"


class CrawlerTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("time.sleep")  # retries must not slow the tests down
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)
        self.drive = FakeDrive()
        self.drive.folder("root", "Course")

    def crawl(self, *folder_ids):
        roots = [FolderRef(i) for i in folder_ids or ("root",)]
        return crawl(self.drive.service(), roots)

    def paths(self, result):
        return sorted(f.path for f in result.files)

    def problems(self, result):
        return sorted((p.drive_id, p.reason) for p in result.problems)

    # Walking the tree

    def test_nested_folders_over_several_pages(self):
        for number in range(5):
            self.drive.file(f"f{number}", f"{number}.pdf", "root")
        self.drive.folder("sub", "Notes", "root")
        self.drive.folder("deep", "2025", "sub")
        self.drive.file("n", "n.pdf", "deep", content=b"12345")
        result = self.crawl()
        self.assertEqual(
            self.paths(result),
            [f"Course/{n}.pdf" for n in range(5)] + ["Course/Notes/2025/n.pdf"],
        )
        self.assertTrue(result.complete)
        self.assertEqual(result.problems, [])
        self.assertEqual(self.drive.actions("list").count("root"), 3)  # 6 items

        found = next(f for f in result.files if f.drive_id == "n")
        self.assertEqual(found.name, "n.pdf")
        self.assertEqual(found.mime_type, fake.PDF)
        self.assertEqual(found.modified_time, "2025-01-01T00:00:00.000Z")
        self.assertEqual(found.size, 5)
        self.assertEqual(found.md5, self.drive.items["n"]["md5Checksum"])
        self.assertIsNone(found.resource_key)

    def test_list_requests_use_the_expected_parameters(self):
        self.crawl()
        query = next(q for kind, _, q, _ in self.drive.requests if kind == "list")
        self.assertEqual(query["q"], "'root' in parents and trashed = false")
        self.assertEqual(query["pageSize"], str(config.DRIVE_PAGE_SIZE))
        self.assertEqual(query["supportsAllDrives"], "true")
        self.assertEqual(query["includeItemsFromAllDrives"], "true")
        for field in (
            "nextPageToken",
            "incompleteSearch",
            "md5Checksum",
            "resourceKey",
            "canDownload",
            "targetResourceKey",
        ):
            self.assertIn(field, query["fields"])
        get = next(q for kind, _, q, _ in self.drive.requests if kind == "get")
        self.assertEqual(get["supportsAllDrives"], "true")

    def test_trashed_files_are_not_listed(self):
        self.drive.file("old", "old.pdf", "root", trashed=True)
        self.assertEqual(self.crawl().files, [])

    def test_slash_in_a_name_does_not_create_a_folder_level(self):
        self.drive.folder("sub", "Tut/Lab", "root")
        self.drive.file("f", "set 1/2.pdf", "sub")
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/Tut_Lab/set 1_2.pdf"])
        self.assertEqual(result.files[0].name, "set 1/2.pdf")

    def test_several_roots_and_a_repeated_root(self):
        self.drive.folder("other", "Extra")
        self.drive.file("a", "a.pdf", "root")
        self.drive.file("b", "b.pdf", "other")
        result = self.crawl("root", "other", "root")
        self.assertEqual(self.paths(result), ["Course/a.pdf", "Extra/b.pdf"])
        self.assertEqual(self.drive.actions("list"), ["root", "other"])

    # Shortcuts

    def test_shortcuts_to_files_and_folders_describe_the_target(self):
        self.drive.folder("elsewhere", "Papers")  # not inside the course folder
        self.drive.file("paper", "paper.pdf", "elsewhere", content=b"abc")
        self.drive.file("lone", "lone.pdf")
        self.drive.shortcut("s1", "Link to papers", "root", "elsewhere", fake.FOLDER)
        self.drive.shortcut("s2", "Link to file", "root", "lone")
        result = self.crawl()
        self.assertEqual(
            self.paths(result), ["Course/Papers/paper.pdf", "Course/lone.pdf"]
        )
        lone = next(f for f in result.files if f.path == "Course/lone.pdf")
        self.assertEqual((lone.drive_id, lone.mime_type), ("lone", fake.PDF))
        self.assertTrue(result.complete)

    def test_file_reachable_twice_is_listed_once_at_its_real_location(self):
        self.drive.folder("sub", "Real", "root")
        self.drive.file("f", "f.pdf", "sub")
        # "A shortcut" sorts before "Real", but the real location should still win.
        self.drive.shortcut("s", "A shortcut", "root", "f")
        self.drive.link("root", "f2")
        self.drive.file("f2", "twice.pdf")
        self.drive.link("sub", "f2")
        result = self.crawl()
        self.assertEqual(
            self.paths(result), ["Course/Real/f.pdf", "Course/twice.pdf"]
        )
        self.assertEqual(result.problems, [])

    def test_folder_shortcut_back_to_a_parent_does_not_loop(self):
        self.drive.page_size = 100  # one list request per folder
        self.drive.folder("sub", "Sub", "root")
        self.drive.file("f", "f.pdf", "sub")
        self.drive.shortcut("up", "Back", "sub", "root", fake.FOLDER)
        self.drive.shortcut("self", "Self", "sub", "sub", fake.FOLDER)
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/Sub/f.pdf"])
        self.assertEqual(self.drive.actions("list"), ["root", "sub"])
        self.assertTrue(result.complete)

    def test_folders_linking_to_each_other_do_not_loop(self):
        self.drive.folder("a", "A")
        self.drive.folder("b", "B")
        self.drive.shortcut("to_a", "to A", "root", "a", fake.FOLDER)
        self.drive.shortcut("to_b", "to B", "a", "b", fake.FOLDER)
        self.drive.shortcut("back", "back", "b", "a", fake.FOLDER)
        self.drive.file("f", "f.pdf", "b")
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/A/B/f.pdf"])
        self.assertEqual(self.drive.actions("list"), ["root", "a", "b"])

    def test_shortcuts_pointing_at_each_other_do_not_loop(self):
        # Drive should not allow this, but the crawler must end even if it happens.
        self.drive.shortcut("s1", "one", "root", "s2", fake.SHORTCUT)
        self.drive.shortcut("s2", "two", None, "s1", fake.SHORTCUT)
        result = self.crawl()
        self.assertEqual(result.files, [])
        self.assertEqual(self.drive.actions("get"), ["root", "s2"])

    def test_missing_file_target_is_a_broken_shortcut(self):
        self.drive.shortcut("s", "gone.pdf", "root", "missing")
        self.drive.file("ok", "ok.pdf", "root")
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/ok.pdf"])
        (problem,) = result.problems
        self.assertEqual(
            (problem.drive_id, problem.path, problem.reason),
            ("missing", "Course/gone.pdf", "broken_shortcut"),
        )
        self.assertTrue(result.complete)

    def test_missing_folder_target_makes_the_crawl_incomplete(self):
        self.drive.shortcut("s", "gone", "root", "missing", fake.FOLDER)
        result = self.crawl()
        self.assertEqual(self.problems(result), [("missing", "broken_shortcut")])
        self.assertFalse(result.complete)

    def test_restricted_target(self):
        self.drive.file("secret", "secret.pdf")
        self.drive.shortcut("s", "secret.pdf", "root", "secret")
        self.drive.fail("get", "secret", 403, "insufficientFilePermissions")
        result = self.crawl()
        self.assertEqual(self.problems(result), [("secret", "no_access")])
        self.assertTrue(result.complete)

    def test_shortcut_without_a_target_and_to_a_trashed_file(self):
        self.drive.add("empty", "empty", fake.SHORTCUT, "root")
        self.drive.file("binned", "binned.pdf", trashed=True)
        self.drive.shortcut("s", "binned.pdf", "root", "binned")
        result = self.crawl()
        self.assertEqual(result.files, [])
        self.assertEqual(
            self.problems(result),
            [("empty", "broken_shortcut"), ("s", "broken_shortcut")],
        )
        self.assertTrue(result.complete)

    # Things that cannot be listed or downloaded

    def test_restricted_folder_is_reported_and_the_rest_is_listed(self):
        self.drive.folder("closed", "Closed", "root")
        self.drive.folder("open", "Open", "root")
        self.drive.file("f", "f.pdf", "open")
        self.drive.fail("list", "closed", 403, "insufficientFilePermissions")
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/Open/f.pdf"])
        (problem,) = result.problems
        self.assertEqual(
            (problem.drive_id, problem.path, problem.reason),
            ("closed", "Course/Closed", "no_access"),
        )
        self.assertFalse(result.complete)
        self.sleep.assert_not_called()  # a permission error is not retried

    def test_folder_that_may_not_be_opened_is_not_listed(self):
        self.drive.folder(
            "limited", "Limited", "root", capabilities={"canListChildren": False}
        )
        result = self.crawl()
        self.assertEqual(self.problems(result), [("limited", "no_access")])
        self.assertEqual(self.drive.actions("list"), ["root"])
        self.assertFalse(result.complete)

    def test_missing_root_does_not_stop_other_roots(self):
        self.drive.file("f", "f.pdf", "root")
        result = self.crawl("nowhere", "root")
        self.assertEqual(self.paths(result), ["Course/f.pdf"])
        self.assertEqual(self.problems(result), [("nowhere", "not_found")])
        self.assertFalse(result.complete)

    def test_trashed_root_and_root_that_is_a_file(self):
        self.drive.folder("binned", "Binned", trashed=True)
        self.drive.file("f", "f.pdf")
        result = self.crawl("binned", "f")
        self.assertEqual(
            self.problems(result), [("binned", "trashed"), ("f", "not_a_folder")]
        )
        self.assertEqual(result.files, [])
        self.assertFalse(result.complete)

    def test_download_restricted_file_is_only_a_problem(self):
        self.drive.file(
            "locked", "locked.pdf", "root", capabilities={"canDownload": False}
        )
        self.drive.shortcut("s", "again.pdf", "root", "locked")
        result = self.crawl()
        self.assertEqual(result.files, [])
        self.assertEqual(self.problems(result), [("locked", "download_restricted")])
        self.assertTrue(result.complete)

    def test_google_types(self):
        self.drive.google_file("doc", "Notes", "root")
        self.drive.google_file("deck", "Slides", "root", fake.GOOGLE_SLIDES)
        self.drive.google_file("sheet", "Marks", "root", fake.GOOGLE_SHEET)
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/Notes", "Course/Slides"])
        self.assertEqual([(f.size, f.md5) for f in result.files], [(None, None)] * 2)
        (problem,) = result.problems
        self.assertEqual(
            (problem.drive_id, problem.reason, problem.detail),
            ("sheet", "unsupported_google_type", fake.GOOGLE_SHEET),
        )
        self.assertTrue(result.complete)

    def test_incomplete_search(self):
        self.drive.file("f", "f.pdf", "root")
        self.drive.incomplete.add("root")
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/f.pdf"])
        self.assertEqual(self.problems(result), [("root", "incomplete_listing")])
        self.assertFalse(result.complete)

    def test_failure_on_a_later_page_keeps_earlier_files(self):
        for number in range(4):
            self.drive.file(f"f{number}", f"{number}.pdf", "root")
        self.drive.fail("list", "root", 500, "backendError", after=1)
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/0.pdf", "Course/1.pdf"])
        self.assertEqual(self.problems(result), [("root", "request_failed")])
        self.assertFalse(result.complete)
        self.assertEqual(self.sleep.call_count, config.DRIVE_RETRIES)

    def test_rate_limits_are_retried(self):
        self.drive.file("f", "f.pdf", "root")
        self.drive.fail("list", "root", 403, "userRateLimitExceeded", times=2)
        self.drive.fail("get", "root", 429, "rateLimitExceeded", times=1)
        result = self.crawl()
        self.assertEqual(self.paths(result), ["Course/f.pdf"])
        self.assertTrue(result.complete)
        self.assertEqual(self.sleep.call_count, 3)

    def test_network_failure_is_reported(self):
        self.drive.folder("sub", "Sub", "root")
        self.drive.fail("list", "sub", error=ConnectionResetError())
        result = self.crawl()
        self.assertEqual(self.problems(result), [("sub", "request_failed")])
        self.assertFalse(result.complete)

    def test_failed_sign_in_stops_the_crawl(self):
        self.drive.fail("list", "root", error=RefreshError("invalid_grant"))
        with self.assertRaises(RefreshError):
            self.crawl()

    # Shared drives and resource keys

    def test_resource_keys_are_sent_and_recorded(self):
        self.drive.folder("shared", "Shared")
        self.drive.file("inside", "inside.pdf", "shared", resourceKey="k-file")
        self.drive.shortcut(
            "s", "link", "root", "shared", fake.FOLDER, target_key="k-target"
        )
        result = crawl(self.drive.service(), [FolderRef("root", "k-root")])
        sent = [
            (kind, item_id, headers.get(HEADER))
            for kind, item_id, _, headers in self.drive.requests
        ]
        self.assertEqual(
            sent,
            [
                ("get", "root", "root/k-root"),
                ("list", "root", "root/k-root"),
                ("get", "shared", "shared/k-target"),
                ("list", "shared", "shared/k-target"),
            ],
        )
        self.assertEqual(result.files[0].resource_key, "k-file")

    def test_resource_key_of_a_file_target_comes_from_the_shortcut(self):
        self.drive.file("t", "t.pdf")
        self.drive.shortcut("s", "t.pdf", "root", "t", target_key="k-target")
        self.assertEqual(self.crawl().files[0].resource_key, "k-target")


if __name__ == "__main__":
    unittest.main()
