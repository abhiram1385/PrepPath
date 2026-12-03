"""The owner's check of the evaluation question files, and the loaders skipping dropped rows."""

import csv
import tempfile
import unittest
from pathlib import Path

from preppath.chat import evaluate
from preppath.chat import question_check as qc
from preppath.index import compare

RETRIEVAL = [
    {"question": "How is missing rainfall estimated?", "file": "C/L3.pdf", "pages": "4", "source": "paper",
     "notes": "DRAFT", "also": ""},
    {"question": "What is a rain gauge network?", "file": "C/L3.pdf", "pages": "5;6", "source": "own",
     "notes": "DRAFT", "also": ""},
]
ANSWER = [
    {"question": "What is relative humidity?", "answerable": "yes", "file": "C/L5.pdf", "pages": "5",
     "also": "", "key_points": "e / es", "kind": "own", "notes": "DRAFT"},
    {"question": "Who won the 2010 World Cup?", "answerable": "no", "file": "", "pages": "",
     "also": "", "key_points": "", "kind": "off_topic", "notes": "DRAFT"},
]


def write(path: Path, rows: list[dict]) -> Path:
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


class QuestionCheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.retrieval = write(self.folder / "XY_questions.csv", RETRIEVAL)
        self.answer = write(self.folder / "XY_answer_questions.csv", ANSWER)

    def test_check_columns_are_added_and_old_columns_kept(self):
        header, rows = qc.load_rows(self.retrieval)
        self.assertEqual(header, [*RETRIEVAL[0], qc.CHECK, qc.OWNER_NOTE])
        self.assertEqual(qc.counts(rows), {"": 2, qc.OK: 0, qc.FIX: 0, qc.DROP: 0})

    def test_each_check_is_saved_at_once(self):
        qc.set_check(self.retrieval, RETRIEVAL[0]["question"], qc.OK)
        qc.set_check(self.retrieval, RETRIEVAL[1]["question"] + "  ", qc.FIX, " page 6 is wrong ")
        _, rows = qc.load_rows(self.retrieval)
        self.assertEqual([(qc.check_of(r), r[qc.OWNER_NOTE]) for r in rows],
                         [(qc.OK, ""), (qc.FIX, "page 6 is wrong")])
        self.assertEqual(rows[0]["notes"], "DRAFT")  # nothing else changes

    def test_a_fix_needs_a_note_and_unknown_questions_or_checks_are_refused(self):
        for args in ((RETRIEVAL[0]["question"], qc.FIX, " "), ("Not in the file", qc.OK),
                     (RETRIEVAL[0]["question"], "maybe")):
            with self.assertRaises(qc.CheckFileError):
                qc.set_check(self.retrieval, *args)
        _, rows = qc.load_rows(self.retrieval)
        self.assertEqual(qc.counts(rows)[""], 2)

    def test_unknown_words_in_the_check_column_count_as_not_checked(self):
        self.assertEqual(qc.check_of({qc.CHECK: " OK "}), qc.OK)
        self.assertEqual(qc.check_of({qc.CHECK: "looks fine"}), "")

    def test_added_question_is_checked_and_repeats_are_refused(self):
        qc.add_question(self.answer, {"question": "Why do clouds form?", "answerable": "no", "kind": "own"})
        _, rows = qc.load_rows(self.answer)
        self.assertEqual((rows[-1]["question"], qc.check_of(rows[-1])), ("Why do clouds form?", qc.OK))
        for values in ({"question": "why do clouds form?"}, {"question": " "}):
            with self.assertRaises(qc.CheckFileError):
                qc.add_question(self.answer, values)

    def test_question_files_are_named_per_course(self):
        files = qc.question_files("XY", self.folder)
        self.assertEqual(files[qc.ANSWER].name, "XY_answer_questions.csv")

    def test_both_loaders_skip_dropped_rows_and_keep_the_rest(self):
        qc.set_check(self.retrieval, RETRIEVAL[1]["question"], qc.DROP)
        qc.set_check(self.answer, ANSWER[1]["question"], qc.DROP)
        qc.set_check(self.answer, ANSWER[0]["question"], qc.FIX, "add a key point")
        self.assertEqual([q.text for q in compare.load_questions(self.retrieval)], [RETRIEVAL[0]["question"]])
        items = evaluate.load_items(self.retrieval, self.answer)
        self.assertEqual([i.text for i in items], [RETRIEVAL[0]["question"], ANSWER[0]["question"]])


if __name__ == "__main__":
    unittest.main()
