"""The GitHub Actions workflow (Phase 9): no secrets, pinned actions, and the
CI requirements pinned to the versions installed on the laptop."""

import re
import unittest

from preppath.config import ROOT

WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
CI_REQUIREMENTS = ROOT / "requirements-ci.txt"
LOCK = ROOT / "requirements-lock-windows.txt"


def pins(path):
    """name -> version for each `name==version` line of a requirements file."""
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"([A-Za-z0-9_.-]+)==([^\s#]+)", line.strip())
        if match:
            found[match.group(1).lower()] = match.group(2)
    return found


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")

    def test_uses_no_secrets_and_only_reads_the_repository(self):
        self.assertNotIn("secrets.", self.text)
        self.assertNotIn("SUPABASE", self.text)
        self.assertNotIn("GEMINI", self.text)
        self.assertIn("permissions:\n  contents: read", self.text)
        self.assertIn("persist-credentials: false", self.text)

    def test_every_action_is_pinned_to_a_commit(self):
        uses = re.findall(r"uses:\s*(\S+)", self.text)
        self.assertTrue(uses)
        for action in uses:
            with self.subTest(action=action):
                self.assertRegex(action, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")

    def test_runs_every_test_on_python_313_with_the_ci_requirements(self):
        self.assertIn('python-version: "3.13"', self.text)
        self.assertIn("pip install -r requirements-ci.txt", self.text)
        self.assertIn("python -m pytest", self.text)


class CiRequirementsTest(unittest.TestCase):
    def test_versions_match_the_laptop(self):
        laptop = pins(LOCK)
        for name, version in pins(CI_REQUIREMENTS).items():
            with self.subTest(name=name):
                self.assertEqual(laptop.get(name), version)

    def test_builds_on_the_app_and_test_requirements(self):
        self.assertIn("-r requirements-dev.txt", CI_REQUIREMENTS.read_text(encoding="utf-8"))
        self.assertNotIn("docling==", CI_REQUIREMENTS.read_text(encoding="utf-8"))  # no models in CI


if __name__ == "__main__":
    unittest.main()
