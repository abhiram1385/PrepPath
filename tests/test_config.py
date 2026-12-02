import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config

HAS_DOTENV = importlib.util.find_spec("dotenv") is not None


class RequireSettingsTest(unittest.TestCase):
    def test_returns_stripped_values_when_all_present(self):
        env = {"QDRANT_URL": "https://example.invalid", "QDRANT_API_KEY": " abc "}
        self.assertEqual(
            config.require_settings("search", env),
            {"QDRANT_URL": "https://example.invalid", "QDRANT_API_KEY": "abc"},
        )

    def test_names_every_missing_setting(self):
        with self.assertRaises(config.MissingSettingsError) as caught:
            config.require_settings("search", {})
        self.assertIn("QDRANT_URL", str(caught.exception))
        self.assertIn("QDRANT_API_KEY", str(caught.exception))

    def test_blank_value_counts_as_missing(self):
        with self.assertRaises(config.MissingSettingsError):
            config.require_settings("llm", {"GEMINI_API_KEY": "   "})

    def test_error_does_not_contain_values_that_are_set(self):
        env = {"QDRANT_API_KEY": "do-not-print-me"}
        with self.assertRaises(config.MissingSettingsError) as caught:
            config.require_settings("search", env)
        self.assertNotIn("do-not-print-me", str(caught.exception))

    def test_reads_the_process_environment_by_default(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "from-environment"}):
            self.assertEqual(
                config.require_settings("llm"),
                {"GEMINI_API_KEY": "from-environment"},
            )

    def test_unknown_feature_is_rejected(self):
        with self.assertRaises(KeyError):
            config.require_settings("nonsense", {})


class EnvExampleTest(unittest.TestCase):
    def setUp(self):
        lines = (config.ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
        self.entries = dict(
            line.split("=", 1) for line in lines if line and not line.startswith("#")
        )

    def test_lists_every_required_setting(self):
        required = {n for names in config.REQUIRED_SETTINGS.values() for n in names}
        self.assertEqual(required - self.entries.keys(), set())

    def test_contains_no_values_except_the_client_file_path(self):
        filled = {name for name, value in self.entries.items() if value.strip()}
        self.assertEqual(filled, {"GOOGLE_OAUTH_CLIENT_FILE"})


class LoadEnvTest(unittest.TestCase):
    def test_missing_file_is_ignored(self):
        config.load_env(Path(tempfile.gettempdir()) / "preppath-no-such-file.env")

    @unittest.skipUnless(HAS_DOTENV, "python-dotenv is not installed")
    def test_file_values_do_not_override_the_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            env_file = Path(folder) / ".env"
            env_file.write_text("PREPPATH_A=file\nPREPPATH_B=file\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"PREPPATH_A": "already-set"}):
                config.load_env(env_file)
                self.assertEqual(os.environ["PREPPATH_A"], "already-set")
                self.assertEqual(os.environ["PREPPATH_B"], "file")


if __name__ == "__main__":
    unittest.main()
