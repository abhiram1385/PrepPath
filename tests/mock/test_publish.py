"""Publishing mock papers: only whole, approved papers; never the passages' text."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from preppath.mock import publish
from preppath.mock import questions as mock
from tests.lessons.test_lesson import PASSAGES
from tests.mock.test_questions import BLUEPRINT, TOPIC, FakeLLM, numerical, theory, truefalse


def written():
    return mock.generate(BLUEPRINT, "XY101-endsem-1", "Mock endsem 1", {"infiltration": TOPIC},
                         {"infiltration": PASSAGES}, FakeLLM([truefalse(), numerical(), theory()]))


class FakeTable:
    def __init__(self, client, name):
        self.client, self.name, self.query = client, name, {}

    def upsert(self, rows, **options):
        self.client.upserts.append((self.name, rows, options))
        return self

    def select(self, *columns):
        return self

    def eq(self, column, value):
        return self

    def delete(self, **options):
        self.client.deleted.append(self.name)
        return self

    def in_(self, column, values):
        self.client.removed += list(values)
        return self

    def execute(self):
        class Response:
            data = self.client.present
        return Response()


class FakeClient:
    def __init__(self, present):
        self.present, self.upserts, self.deleted, self.removed = present, [], [], []

    def table(self, name):
        return FakeTable(self, name)


class PublishTest(unittest.TestCase):
    def test_only_whole_approved_papers(self):
        paper = written()
        self.assertEqual(publish.ready(paper), ["3 questions are not approved"])
        approved = replace(paper, questions=[dict(q, status=mock.APPROVED) for q in paper.questions])
        self.assertEqual(publish.ready(approved), [])
        holes = replace(approved, questions=approved.questions[:2])
        self.assertEqual(publish.ready(holes), ["1 slots have no question"])

    def test_row_has_what_students_need_and_no_passage_text(self):
        paper = replace(written(), questions=[dict(q, status=mock.APPROVED) for q in written().questions])
        row = publish.paper_row(paper)
        self.assertEqual((row["paper_id"], row["marks"], row["minutes"], row["warning"]),
                         ("XY101-endsem-1", 7.5, 30, "Only 1 paper."))
        self.assertEqual(row["based_on"], ["endsem 2025 Part I"])
        tf, num, _ = row["questions"]
        self.assertEqual(tf["correct"], [0])
        self.assertTrue(tf["negative"])
        self.assertEqual(num["parts"][1], {"text": "Give that difference in cm/min.", "answer": 0.0883,
                                           "unit": "cm/min", "marks": 2.5})
        self.assertEqual(num["sources"][1]["file_name"], "Tut.pdf")
        text = str(row)
        self.assertNotIn("Horton's equation f = fc", text)  # a passage's text
        self.assertNotIn("expression", text)
        self.assertNotIn("solver", text)
        self.assertNotIn("review_note", text)

    def test_mirror_and_local_copy(self):
        row = publish.paper_row(written())
        client = FakeClient(present=[{"paper_id": "XY101-endsem-1"}, {"paper_id": "XY101-old-1"}])
        self.assertEqual(publish.publish(client, "XY101", [row]), (1, 1))
        self.assertEqual(client.upserts[0][0], "mock_papers")
        self.assertEqual(client.removed, ["XY101-old-1"])
        with tempfile.TemporaryDirectory() as folder:
            copy = publish.PublishedMocks(Path(folder))
            self.assertEqual(copy.papers("XY101"), [])
            copy.save("XY101", [row])
            self.assertEqual(copy.papers("XY101")[0]["paper_id"], "XY101-endsem-1")


if __name__ == "__main__":
    unittest.main()
