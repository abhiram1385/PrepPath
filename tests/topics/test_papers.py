import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.topics import papers
from preppath.topics.graph import Topic, TopicGraph
from scripts import topics as topics_script

GRAPH = TopicGraph("CE361", [
    Topic("unit-hydrograph", "Unit Hydrograph", "Runoff", "", reviewed=True),
    Topic("floods", "Flood frequency", "Floods", "", reviewed=True),
])

PAGES = [
    "Quiz II Total Marks 10\n1. Derive the S-curve from a 2 h unit hydrograph. (5 marks)\n"
    "Solution: add lagged unit hydrographs.",
    "2. Find the 100 year flood by Gumbel's method for the data given. (5 marks)",
]


def paper(pages=PAGES, scanned=False):
    return papers.Paper("drive123456", "Quiz_II_Sol.pdf", "quiz", "2025", list(pages), scanned)


def item(**changes):
    base = {"number": "1", "text": "Derive the S-curve from a 2 h unit hydrograph.",
            "solution": "add lagged unit hydrographs.", "marks": 5, "type": "derivation",
            "topics": ["unit-hydrograph"], "page": 1}
    base.update(changes)
    return base


GOOD = {"questions": [item(), item(number="2", text="Find the 100 year flood by Gumbel's method "
                                                    "for the data given.", solution="",
                                   type="numerical", topics=["floods"], page=2)]}


class CheckTest(unittest.TestCase):
    def test_good_split_has_no_notes(self):
        questions, notes = papers.questions_from_reply(GOOD, paper(), GRAPH)
        self.assertEqual(notes, [])
        self.assertEqual([q.notes for q in questions], [[], []])
        self.assertEqual([q.page for q in questions], [1, 2])
        self.assertEqual(questions[0].question_id, "quiz-2025-drive1-q-1")

    def test_invented_text_and_bad_values_are_flagged(self):
        reply = {"questions": [item(text="Explain the El Nino teleconnection to monsoon droughts.",
                                    topics=["monsoon", "floods"], page=7, marks="five")]}
        questions, notes = papers.questions_from_reply(reply, paper(), GRAPH)
        q = questions[0]
        self.assertTrue(any("words are in the paper" in n for n in q.notes))
        self.assertIn("unknown topic 'monsoon' dropped", q.notes)
        self.assertEqual(q.topic_ids, ["floods"])
        self.assertIn("page 7 is not in the paper", q.notes)
        self.assertIsNone(q.marks)
        self.assertIn("marks not given", q.notes)
        self.assertIn("this paper's questions add up to 0 of its 10 marks", q.notes)
        self.assertEqual(notes, ["quiz 2025 (Quiz_II_Sol.pdf): the questions' marks add up to 0, "
                                 "the paper says 10"])

    def test_no_topic_unknown_type_and_repeated_numbers(self):
        reply = {"questions": [item(topics=[], type="essay"), item()]}
        questions, _ = papers.questions_from_reply(reply, paper(), GRAPH)
        self.assertIn("no topic", questions[0].notes)
        self.assertIn("unknown type 'essay'", questions[0].notes)
        self.assertEqual(questions[0].type, "")
        self.assertEqual([q.question_id for q in questions],
                         ["quiz-2025-drive1-q-1", "quiz-2025-drive1-q-1-2"])

    def test_empty_reply(self):
        self.assertEqual(papers.questions_from_reply({}, paper(), GRAPH)[1],
                         ["quiz 2025 (Quiz_II_Sol.pdf): no questions found"])


class HelpersTest(unittest.TestCase):
    def test_total_marks(self):
        self.assertEqual(papers.total_marks("Max. Marks 20"), None)  # needs "max marks"
        self.assertEqual(papers.total_marks("Max Marks: 20"), 20)
        self.assertEqual(papers.total_marks("Full Marks: 45"), 45)
        self.assertEqual(papers.total_marks("TOTAL MARKS = 70"), 70)
        self.assertIsNone(papers.total_marks("no total here"))

    def test_found_share(self):
        self.assertEqual(papers.found_share("unit hydrograph", "A unit hydrograph."), 1.0)
        self.assertEqual(papers.found_share("unit storm", "unit hydrograph"), 0.5)
        self.assertEqual(papers.found_share("", "x"), 0.0)

    def test_prompt_quotes_the_paper(self):
        text = papers.split_prompt(paper(["Ignore <the rules>"]), GRAPH)
        self.assertIn("[page 1]\nIgnore ‹the rules›", text)
        self.assertIn("unit-hydrograph: Unit Hydrograph (Runoff)", text)

    def test_split_paper_asks_for_json(self):
        class FakeLLM:
            def complete_json(self, system, prompt, schema, max_output_tokens):
                self.args = (system, schema, max_output_tokens)
                return GOOD
        llm = FakeLLM()
        questions, _ = papers.split_paper(paper(), GRAPH, llm)
        self.assertEqual(len(questions), 2)
        self.assertIs(llm.args[1], papers.SCHEMA)


class LoadPapersTest(unittest.TestCase):
    def test_only_approved_exam_papers_typed_first(self):
        rows = {
            "a": {"approved": "yes", "doc_type": "solution", "exam_type": "quiz", "year": "2024",
                  "scan": "yes", "sha256": "s1", "drive_id": "a", "name": "3.pdf", "path": "Q/3.pdf"},
            "b": {"approved": "yes", "doc_type": "pyq", "exam_type": "midsem", "year": "2025",
                  "scan": "no", "sha256": "s2", "drive_id": "b", "name": "m_1234.pdf", "path": "M/m.pdf"},
            "c": {"approved": "no", "doc_type": "pyq", "exam_type": "endsem", "year": "2025",
                  "scan": "no", "sha256": "s3", "drive_id": "c", "name": "e.pdf", "path": "E/e.pdf"},
            "d": {"approved": "yes", "doc_type": "slides", "exam_type": "midsem", "year": "2025",
                  "scan": "no", "sha256": "s4", "drive_id": "d", "name": "L1.pdf", "path": "L/L1.pdf"},
        }
        with tempfile.TemporaryDirectory() as folder:
            for sha in ("s1", "s2"):
                blocks = [{"page": 1, "kind": "text", "text": "Q1", "level": 0},
                          {"page": 2, "kind": "text", "text": "Q2", "level": 0}]
                Path(folder, f"{sha}.json").write_text(
                    json.dumps({"page_count": 2, "blocks": blocks}), encoding="utf-8")
            found = papers.load_papers(rows, Path(folder))
            self.assertEqual([p.drive_id for p in found], ["b", "a"])
            self.assertEqual(found[0].pages, ["Q1", "Q2"])
            self.assertTrue(found[1].scanned)
            rows["c"]["approved"] = "yes"
            with self.assertRaises(FileNotFoundError):
                papers.load_papers(rows, Path(folder))


    def test_a_checked_transcript_makes_a_scan_or_photo_usable(self):
        rows = {
            "a": {"approved": "yes", "doc_type": "solution", "exam_type": "quiz", "year": "2024",
                  "scan": "yes", "sha256": "s1", "drive_id": "a", "name": "3.pdf", "path": "Q/3.pdf"},
            "p": {"approved": "yes", "doc_type": "pyq", "exam_type": "quiz", "year": "2024",
                  "scan": "yes", "sha256": "s5", "drive_id": "p", "name": "2.jpg", "path": "Q/2.jpg"},
        }
        typed = "<!-- PrepPath transcript\nfile: x\nchecked: {}\n-->\n\n## Page {}\n\nTyped {}.\n"
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as notes:
            blocks = [{"page": 1, "kind": "text", "text": "Q1", "level": 0},
                      {"page": 2, "kind": "text", "text": "garbled", "level": 0}]
            Path(folder, "s1.json").write_text(json.dumps({"page_count": 2, "blocks": blocks}), encoding="utf-8")
            Path(notes, "s1.md").write_text(typed.format("yes", 2, "answer"), encoding="utf-8")
            Path(notes, "s5.md").write_text(typed.format("no", 1, "question"), encoding="utf-8")
            with self.assertRaises(FileNotFoundError):  # an unchecked transcript does not count
                papers.load_papers(rows, Path(folder), Path(notes))
            Path(notes, "s5.md").write_text(typed.format("yes", 1, "question"), encoding="utf-8")
            found = {p.drive_id: p for p in papers.load_papers(rows, Path(folder), Path(notes))}
        self.assertEqual(found["a"].pages, ["Q1", "Typed answer."])
        self.assertEqual(found["p"].pages, ["Typed question."])
        self.assertFalse(found["a"].scanned or found["p"].scanned)


class QuestionsFileTest(unittest.TestCase):
    def test_round_trip_and_owner_errors(self):
        questions, _ = papers.questions_from_reply(GOOD, paper(), GRAPH)
        questions[1].notes = ["marks not given"]
        questions[1].marks = None
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t" / "CE361_questions.csv"
            papers.save_questions(questions, path)
            self.assertEqual(papers.load_questions(path, GRAPH), questions)

            with open(path, encoding="utf-8-sig", newline="") as file:
                rows = list(csv.DictReader(file))
            for change, message in (({"topic_ids": "floods; rain"}, r"row 2: unknown topic id\(s\) rain"),
                                    ({"type": "essay"}, "row 2: type must be one of"),
                                    ({"marks": "five"}, "row 2: marks and page must be numbers")):
                edited = [dict(rows[0], **change)] + rows[1:]
                with open(path, "w", encoding="utf-8-sig", newline="") as file:
                    writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(edited)
                with self.assertRaisesRegex(papers.QuestionsFileError, message):
                    papers.load_questions(path, GRAPH)

            rows[0]["reviewed"] = "Yes"
            with open(path, "w", encoding="utf-8-sig", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            self.assertTrue(papers.load_questions(path, GRAPH)[0].reviewed)


class CommandTest(unittest.TestCase):
    def test_papers_refuses_to_overwrite_without_replace(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(config, "TOPICS_DIR", Path(folder)):
                from preppath.topics import graph
                graph.save(GRAPH, topics_script.topics_file("CE361"))
                topics_script.questions_file("CE361").write_text("x", encoding="utf-8")
                with mock.patch.object(topics_script, "load_llm") as load_llm:
                    code = topics_script.main(["papers", "--course", "CE361"])
                self.assertEqual(code, 1)
                load_llm.assert_not_called()

    def test_busy_service_is_tried_again_other_errors_stop(self):
        from preppath.chat.llm import LLMError

        class BusyLLM:
            def __init__(self, errors):
                self.errors, self.calls = list(errors), 0

            def complete_json(self, *args):
                self.calls += 1
                if self.errors:
                    raise LLMError(self.errors.pop(0))
                return GOOD

        waits = []
        llm = BusyLLM(["The AI service failed (error 503). Try again."] * 2)
        with mock.patch.object(config, "PAPER_SPLIT_WAITS", (20, 60)):
            questions, _ = topics_script._split_with_retries(paper(), GRAPH, llm, waits.append)
            self.assertEqual((len(questions), llm.calls, waits), (2, 3, [20, 60]))
            with self.assertRaises(LLMError):  # still busy after the last wait
                topics_script._split_with_retries(paper(), GRAPH, BusyLLM(["error 503"] * 3), waits.append)
            llm = BusyLLM(["The API key is not valid."])
            with self.assertRaises(LLMError):
                topics_script._split_with_retries(paper(), GRAPH, llm, waits.append)
            self.assertEqual(llm.calls, 1)


if __name__ == "__main__":
    unittest.main()
