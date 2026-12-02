"""Check that secrets and course material cannot be committed by accident."""

import subprocess
import unittest

from preppath.config import ROOT

MUST_BE_IGNORED = [
    ".env",
    ".env.local",
    "secrets/google_oauth_client.json",
    ".streamlit/secrets.toml",
    "client_secret_123.json",
    "credentials.json",
    "token.json",
    "data/courses.local.json",
    "data/raw/CE361/lecture01.pdf",
    "data/review.csv",
    "somewhere/else/midsem.pdf",
    "notes.pptx",
    "230000_student_submission.zip",
    ".venv/Lib/site.py",
]

MUST_BE_COMMITTABLE = [
    ".env.example",
    "preppath/config.py",
    "streamlit_app.py",
    "requirements.txt",
    "docs/evidence.md",
    "tests/fixtures/sample.pdf",
    "tests/fixtures/ingest/labels.csv",
]


def is_ignored(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", path],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(f"git check-ignore failed: {result.stderr.strip()}")
    return result.returncode == 0


class GitIgnoreTest(unittest.TestCase):
    def test_secrets_and_material_are_ignored(self):
        for path in MUST_BE_IGNORED:
            with self.subTest(path=path):
                self.assertTrue(is_ignored(path))

    def test_project_files_are_not_ignored(self):
        for path in MUST_BE_COMMITTABLE:
            with self.subTest(path=path):
                self.assertFalse(is_ignored(path))


if __name__ == "__main__":
    unittest.main()
