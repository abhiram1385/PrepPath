import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from preppath.lessons import lesson, publish
from tests.lessons.test_lesson import GOOD
from tests.topics.test_publish import FakeClient

DRAFT = lesson.Lesson("CE361", "rain", "detailed", GOOD, [{"number": 1, "chunk_id": "c1"}], "m",
                      "2026-12-03")


class LessonRowsTest(unittest.TestCase):
    def test_only_approved_lessons_with_content_of_reviewed_topics(self):
        lessons = [replace(DRAFT, status="approved"),
                   replace(DRAFT, topic_id="floods"),  # not reviewed by the owner
                   replace(DRAFT, topic_id="wells", status="approved"),  # topic not in the graph
                   replace(DRAFT, topic_id="snow", status="approved", content={})]  # no lesson
        rows = publish.lesson_rows(lessons, {"rain", "floods", "snow"})
        self.assertEqual([r["lesson_id"] for r in rows], ["rain.detailed"])
        self.assertEqual((rows[0]["content"], rows[0]["passages"], rows[0]["generated"]),
                         (GOOD, [{"number": 1, "chunk_id": "c1"}], "2026-12-03"))
        self.assertNotIn("status", rows[0])

    def test_publish_mirrors_and_keeps_a_laptop_copy(self):
        client = FakeClient({"lessons": ["rain.detailed", "old.detailed"]})
        rows = publish.lesson_rows([replace(DRAFT, status="approved")], {"rain"})
        self.assertEqual(publish.publish(client, "CE361", rows), (1, 1))
        self.assertEqual(client.calls[0][1], ("upsert", 1, "course_code,lesson_id"))
        self.assertEqual(client.calls[-1][2], [("course_code", "CE361"), ("lesson_id", ["old.detailed"])])
        with tempfile.TemporaryDirectory() as folder:
            copy = publish.PublishedLessons(Path(folder))
            self.assertEqual(copy.lessons("CE361"), [])
            copy.save("CE361", rows)
            self.assertEqual(copy.lessons("CE361"), rows)


if __name__ == "__main__":
    unittest.main()
