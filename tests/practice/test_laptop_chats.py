import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.practice.laptop import LaptopStore
from preppath.store import StoreError


class LaptopChatsTest(unittest.TestCase):
    """Laptop mode keeps the local student's chats in its study file, like the database."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.file = root / "laptop_study.json"
        self.store = LaptopStore(root / "t", root / "l", root / "p", self.file)

    def test_add_list_change_open_delete(self):
        self.assertEqual(self.store.conversations(), [])
        first = self.store.save_conversation(None, "CE361", "what is return period", [{"role": "student"}])
        second = self.store.save_conversation(None, "CE351", "what is a footing", [])
        self.assertEqual((first, second), (1, 2))
        self.assertEqual([c["id"] for c in self.store.conversations()], [2, 1])  # newest first
        self.assertEqual(self.store.save_conversation(first, "CE361", "renamed", [{"role": "x"}]), 1)
        listed = self.store.conversations()
        self.assertEqual([c["id"] for c in listed], [1, 2])  # changed: now the newest
        self.assertEqual(set(listed[0]), {"id", "course_code", "title", "updated_at"})  # no messages in the list
        self.assertEqual(self.store.conversation(1)["messages"], [{"role": "x"}])
        self.assertEqual(self.store.conversations(limit=1)[0]["id"], 1)
        self.store.delete_conversation(1)
        self.assertIsNone(self.store.conversation(1))
        self.assertEqual([c["id"] for c in self.store.conversations()], [2])
        self.assertEqual(self.store.save_conversation(None, "CE361", "again", []), 3)  # ids are not reused
        self.assertIn("chats", json.loads(self.file.read_text(encoding="utf-8")))

    def test_study_data_and_chats_share_the_file_without_losing_each_other(self):
        self.store.save_mastery("CE361", {"rain": 0.5})
        self.store.save_conversation(None, "CE361", "t", [])
        self.store.save_mastery("CE361", {"rain": 0.7})
        self.assertEqual(self.store.mastery("CE361"), {"rain": 0.7})
        self.assertEqual(len(self.store.conversations()), 1)

    def test_too_many_chats_are_refused(self):
        with mock.patch.object(config, "CHAT_MAX_SAVED", 1):
            self.store.save_conversation(None, "CE361", "t", [])
            with self.assertRaises(StoreError):
                self.store.save_conversation(None, "CE361", "t", [])
            self.assertEqual(self.store.save_conversation(1, "CE361", "t", []), 1)  # changing one is fine


if __name__ == "__main__":
    unittest.main()
