"""Opening a local file from the laptop pages works on Windows, macOS and Linux
(GitHub Actions runs on Linux, where os.startfile does not exist)."""

import unittest
from unittest import mock

from scripts import page_tools


class OpenFileTest(unittest.TestCase):
    def test_windows_uses_the_file_association(self):
        startfile = mock.Mock()
        with mock.patch.object(page_tools.sys, "platform", "win32"), \
                mock.patch.object(page_tools.os, "startfile", startfile, create=True):
            page_tools.open_file("data/a.pdf")
        startfile.assert_called_once_with("data/a.pdf")

    def test_macos_and_linux_use_their_opener(self):
        for platform, opener in (("darwin", "open"), ("linux", "xdg-open")):
            with self.subTest(platform=platform), mock.patch.object(page_tools.sys, "platform", platform), \
                    mock.patch.object(page_tools.subprocess, "Popen") as popen:
                page_tools.open_file("data/a.pdf")
                popen.assert_called_once_with([opener, "data/a.pdf"])


if __name__ == "__main__":
    unittest.main()
