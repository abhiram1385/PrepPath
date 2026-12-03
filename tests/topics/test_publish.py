import re
import unittest
from pathlib import Path

from preppath.topics import publish
from preppath.topics.coverage import TopicCoverage
from preppath.topics.graph import Topic, TopicGraph
from preppath.topics.papers import Question
from preppath.topics.weights import pyq_weights

ROOT = Path(__file__).resolve().parents[2]
GRAPH = TopicGraph("CE361", [Topic("floods", "Floods", "U2", "Peak flows", prerequisites=["rain"]),
                             Topic("rain", "Rain", "U1", "")])
COVERAGE = [TopicCoverage("floods", "partial", 1, 1, 0, 0), TopicCoverage("rain", "covered", 5, 2, 1, 0)]


def question(qid, reviewed, marks=5.0):
    return Question(qid, "drive1", "Quiz.pdf", "quiz", "2025", 1, qid, marks, "numerical",
                    ["floods"], "Find the peak.", "", reviewed)


class RowsTest(unittest.TestCase):
    def test_topic_rows(self):
        report = pyq_weights([question("1", True)], GRAPH, blend=0)
        rows = publish.topic_rows(GRAPH, report, COVERAGE)
        floods, rain = rows
        self.assertEqual((floods["study_order"], rain["study_order"]), (2, 1))  # rain first
        self.assertEqual(floods["prerequisite_ids"], ["rain"])
        self.assertEqual((floods["pyq_weight"], floods["pyq_marks"], floods["pyq_papers_total"]), (1.0, 5.0, 1))
        self.assertEqual((rain["coverage"], rain["coverage_detail"]),
                         ("covered", "5 slide or note chunks in 2 files; 1 other chunk"))

    def test_only_reviewed_questions(self):
        rows = publish.question_rows("CE361", [question("1", True), question("2", False)])
        self.assertEqual([r["question_id"] for r in rows], ["1"])
        self.assertEqual((rows[0]["source"], rows[0]["topic_ids"], rows[0]["reviewed"]), ("pyq", ["floods"], True))


class FakeQuery:
    def __init__(self, client, table):
        self.client, self.table, self.action, self.filters = client, table, None, []

    def upsert(self, rows, on_conflict, returning):
        self.action = ("upsert", len(rows), on_conflict)
        return self

    def select(self, column):
        self.action = ("select", column)
        return self

    def delete(self, returning):
        self.action = ("delete",)
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def in_(self, column, values):
        self.filters.append((column, list(values)))
        return self

    def execute(self):
        self.client.calls.append((self.table, self.action, self.filters))
        key = {"topics": "topic_id", "questions": "question_id", "lessons": "lesson_id"}[self.table]
        data = [{key: k} for k in self.client.existing[self.table]] if self.action[0] == "select" else None
        return type("Response", (), {"data": data})()


class FakeClient:
    def __init__(self, existing):
        self.existing, self.calls = existing, []

    def table(self, name):
        return FakeQuery(self, name)


class PublishTest(unittest.TestCase):
    def test_upserts_then_removes_rows_no_longer_on_the_laptop(self):
        client = FakeClient({"topics": ["rain", "old-topic"], "questions": []})
        topics = [{"topic_id": "rain"}, {"topic_id": "floods"}]
        questions = [{"question_id": f"q{i}"} for i in range(450)]
        result = publish.publish(client, "CE361", topics, questions)
        self.assertEqual((result.topics_written, result.topics_removed,
                          result.questions_written, result.questions_removed), (2, 1, 450, 0))
        self.assertIn(("topics", ("upsert", 2, "course_code,topic_id"), []), client.calls)
        self.assertIn(("topics", ("delete",), [("course_code", "CE361"), ("topic_id", ["old-topic"])]),
                      client.calls)
        upserts = [c for c in client.calls if c[0] == "questions" and c[1][0] == "upsert"]
        self.assertEqual([c[1][1] for c in upserts], [200, 200, 50])  # in batches
        # only past-paper rows are candidates for removal: generated ones belong to scripts.practice
        self.assertIn(("questions", ("select", "question_id"), [("course_code", "CE361"), ("source", "pyq")]),
                      client.calls)


class PublishedCopyTest(unittest.TestCase):
    def test_save_and_read_back_like_the_store(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            copy = publish.PublishedCopy(Path(folder))
            self.assertEqual((copy.topics(), copy.questions("CE361")), ([], []))
            copy.save("CE361", [{"course_code": "CE361", "topic_id": "b", "study_order": 2},
                                {"course_code": "CE361", "topic_id": "a", "study_order": 1}],
                      [{"question_id": "q2"}, {"question_id": "q1"}])
            copy.save("AB101", [{"course_code": "AB101", "topic_id": "z", "study_order": 1}], [])
            self.assertEqual([t["topic_id"] for t in copy.topics()], ["z", "a", "b"])
            self.assertEqual([q["question_id"] for q in copy.questions("CE361")], ["q1", "q2"])


class SecretKeyTest(unittest.TestCase):
    def test_app_code_never_reads_the_secret_key(self):
        files = [ROOT / "streamlit_app.py", *(ROOT / "app").rglob("*.py"), *(ROOT / "preppath").rglob("*.py")]
        pattern = re.compile(r"SUPABASE_SECRET_KEY|sb_secret_|require_settings\(\s*[\"']publish")
        offenders = [f.relative_to(ROOT).as_posix() for f in files
                     if f.name != "config.py" and pattern.search(f.read_text(encoding="utf-8"))]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
