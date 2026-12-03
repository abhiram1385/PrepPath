"""The evaluation question page, run with Streamlit's test runner on invented files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.chat import baseline
from preppath.chat import question_check as qc
from preppath.index.chunk_store import ChunkStore
from preppath.index.models import Chunk
from preppath.ingest import pipeline
from scripts.eval_check_app import PAIRS
from tests.chat.test_question_check import ANSWER, RETRIEVAL, write

APP = str(config.ROOT / "scripts" / "eval_check_app.py")
TRICK = "Rain [link](https://example.com) **bold** <b>tag</b>"


class EvalCheckAppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        courses = self.data / "courses.json"
        courses.write_text(json.dumps({"courses": [{
            "code": "XY101", "name": "X", "drive_folders": ["https://drive.google.com/drive/folders/abc"]}]}),
            encoding="utf-8")
        files = qc.question_files("XY101", self.data)
        files[qc.RETRIEVAL].parent.mkdir(parents=True)
        self.retrieval = write(files[qc.RETRIEVAL], RETRIEVAL)
        self.answer = write(files[qc.ANSWER], ANSWER)
        database = pipeline.CourseFiles("XY101", self.data).database
        database.parent.mkdir(parents=True, exist_ok=True)
        with ChunkStore(database) as store:
            store.replace_course("XY101", [Chunk("c1", "XY101", "d1", "h", "C/L3.pdf", "L3.pdf", 4, 0, "",
                                                 TRICK, "slides", "midsem", "2025")])
        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.data)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.assertEqual(len(app.exception), 0, app.exception)
        return app

    def button(self, app, label):
        return next(b for b in app.button if b.label.startswith(label))

    def test_question_with_its_page_text_shown_plainly(self):
        app = self.start()
        texts = " ".join(t.value for t in app.text)
        self.assertIn(RETRIEVAL[0]["question"], texts)
        self.assertIn(TRICK, texts)  # the page text as written, never as Markdown
        self.assertEqual(app.subheader[1].value, "C/L3.pdf, page 4")
        self.assertIn("0 of 2", app.get("progress")[0].proto.text)

    def test_correct_saves_and_moves_to_the_next_open_question(self):
        app = self.start()
        self.button(app, "Correct").click().run()
        _, rows = qc.load_rows(self.retrieval)
        self.assertEqual([qc.check_of(r) for r in rows], [qc.OK, ""])
        self.assertIn("1 of 2", app.get("progress")[0].proto.text)
        self.assertIn(RETRIEVAL[1]["question"], " ".join(t.value for t in app.text))
        self.assertEqual(app.success[0].value, "Saved: correct.")

    def test_fix_without_a_note_is_not_saved_then_drop(self):
        app = self.start()
        self.button(app, "Save as to fix").click().run()
        self.assertIn("Say what to fix", app.error[0].value)
        self.button(app, "Drop").click().run()
        _, rows = qc.load_rows(self.retrieval)
        self.assertEqual(qc.check_of(rows[0]), qc.DROP)

    def test_fix_with_a_note(self):
        app = self.start()
        app.text_input[0].input("page 5 instead").run()
        self.button(app, "Save as to fix").click().run()
        _, rows = qc.load_rows(self.retrieval)
        self.assertEqual((qc.check_of(rows[0]), rows[0][qc.OWNER_NOTE]), (qc.FIX, "page 5 instead"))

    def test_answer_file_and_adding_an_unanswerable_question(self):
        app = self.start()
        app.radio[0].set_value(qc.ANSWER).run()
        self.assertIn("e / es", " ".join(t.value for t in app.text))
        form = app.text_input
        form[1].input("Who invented the umbrella?")
        app.radio[1].set_value("no")
        app.button[-1].click().run()
        self.assertEqual(len(app.exception), 0, app.exception)
        _, rows = qc.load_rows(self.answer)
        self.assertEqual((rows[-1]["question"], rows[-1]["answerable"], qc.check_of(rows[-1])),
                         ("Who invented the umbrella?", "no", qc.OK))

    def test_an_answerable_question_needs_file_and_pages(self):
        app = self.start()
        app.text_input[1].input("What is a hyetograph?")
        app.button[-1].click().run()
        self.assertIn("needs the file", app.error[0].value)
        self.assertEqual(len(qc.load_rows(self.retrieval)[1]), 2)

    def test_everything_checked(self):
        for row in RETRIEVAL:
            qc.set_check(self.retrieval, row["question"], qc.OK)
        app = self.start()
        self.assertEqual(app.success[0].value, "Every question in this file is checked.")


    def test_no_answer_pairs_yet(self):
        app = self.start()
        app.radio[0].set_value(PAIRS).run()
        self.assertIn("scripts.evaluate_chat compare", app.info[0].value)

    def test_blind_pairs_are_graded_and_saved_at_once(self):
        paths = baseline.comparison_files("XY101", self.data)
        sheet = [{"question": q, "key_points": "k", "answer_a": f"A says {TRICK}", "answer_b": "B says",
                  "grade_a": "", "grade_b": "", "notes": ""} for q in ("first?", "second?")]
        baseline.write_blind(sheet, {"first?": baseline.PLAIN, "second?": baseline.PREPPATH},
                             paths["sheet"], paths["key"])
        app = self.start()
        app.radio[0].set_value(PAIRS).run()
        self.assertIn(f"A says {TRICK}", " ".join(t.value for t in app.text))  # shown as written
        self.button(app, "Save the grades").click().run()
        self.assertIn("both answers", app.error[0].value)
        app.radio[1].set_value("right")
        app.radio[2].set_value("partly")
        app.text_input[0].input("B misses the units")
        self.button(app, "Save the grades").click().run()
        self.assertEqual(len(app.exception), 0, app.exception)
        saved = baseline.read_blind(paths["sheet"])
        self.assertEqual((saved[0]["grade_a"], saved[0]["grade_b"], saved[0]["notes"]),
                         ("right", "partly", "B misses the units"))
        self.assertIn("1 of 2", app.get("progress")[0].proto.text)
        self.assertIn("second?", " ".join(t.value for t in app.text))  # moved to the next pair


if __name__ == "__main__":
    unittest.main()
