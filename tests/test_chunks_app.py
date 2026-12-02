"""The chunks page, run with Streamlit's test runner on invented files."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf
from streamlit.testing.v1 import AppTest

from preppath import config
from preppath.index.chunk_store import ChunkStore
from preppath.index.models import Chunk, PageQuality, ParsedFile
from preppath.ingest import models, pipeline, review
from preppath.ingest.store import Store
from scripts import page_tools

APP = str(config.ROOT / "scripts" / "chunks_app.py")
RUN_INDEX = "python -m scripts.index run --course XY101"
TRICK = "See [this link](https://example.com) <b>bold</b> and **stars**"


def make_pdf(path: Path, pages: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as document:
        for number in range(1, pages + 1):
            document.new_page(width=200, height=200).insert_text(
                (20, 50), f"Invented page {number}"
            )
        document.save(path)


def chunk(drive_id, sha, page, position, text, heading="", quality=()):
    return Chunk(
        chunk_id=f"{drive_id}{position}abcdef-0000",
        course_code="XY101",
        drive_id=drive_id,
        sha256=sha,
        path=f"XY101/{drive_id}",
        name=drive_id,
        page=page,
        position=position,
        heading=heading,
        text=text,
        doc_type="pyq",
        exam_type="midsem",
        year="2024",
        quality=list(quality),
    )


class ChunksAppTest(unittest.TestCase):
    """f1: good 2-page PDF with chunks; f2: garbled page 2; f3: parsed, no chunks;
    f4: not approved (must never appear)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        courses = self.data / "courses.json"
        link = "https://drive.google.com/drive/folders/abc"
        courses.write_text(
            json.dumps(
                {"courses": [{"code": "XY101", "name": "X", "drive_folders": [link]}]}
            ),
            encoding="utf-8",
        )
        self.files = pipeline.CourseFiles("XY101", self.data)
        names = {"f1": "Notes 1.pdf", "f2": "Scan 2.pdf", "f3": "Paper 3.pdf",
                 "f4": "Secret 4.pdf"}
        with Store(self.files.database) as store:
            for drive_id, name in names.items():
                make_pdf(self.data / "raw" / f"{drive_id}.pdf", 2)
                sha = f"h-{drive_id}"
                store.upsert_remote(
                    "XY101",
                    models.RemoteFile(
                        drive_id, name, f"XY101/{drive_id}/{name}",
                        "application/pdf", "2025-01-01T00:00:00Z",
                    ),
                )
                store.mark_downloaded("XY101", drive_id, f"raw/{drive_id}.pdf", sha)
                store.save_label(
                    "XY101", models.Label(drive_id, "pyq", "midsem", "2024", 0.8)
                )
                store.save_analysis("XY101", models.Analysis(drive_id, sha, True))
            pipeline.write_review(store, "XY101", self.files)
        for drive_id in ("f1", "f2", "f3"):
            review.save_review_decision(
                self.files.review_csv, drive_id, "pyq", "midsem", "2024", "yes"
            )

        parsed = self.data / config.PARSED_DIR.name
        parsed.mkdir()
        for drive_id, page_two in (("f1", []), ("f2", ["ocr", "garbled"]), ("f3", [])):
            pages = [PageQuality(1, 100, 1.0, 0.0), PageQuality(2, 100, 0.2, 0.5, page_two)]
            record = ParsedFile(f"h-{drive_id}", 1, 2, [], pages)
            (parsed / f"h-{drive_id}.json").write_text(
                json.dumps(record.to_dict()), encoding="utf-8"
            )
        with ChunkStore(self.files.database) as chunks:
            chunks.replace_course(
                "XY101",
                [
                    chunk("f1", "h-f1", 1, 0, "Rainfall is measured in mm.",
                          heading="Precipitation"),
                    chunk("f1", "h-f1", 1, 1, TRICK),
                    chunk("f1", "h-f1", 2, 2, "Runoff follows rainfall."),
                    chunk("f1", "old-hash", 1, 3, "Text from an older version"),
                    chunk("f2", "h-f2", 1, 0, "Scanned page one."),
                    chunk("f2", "h-f2", 2, 1, "x#@ ~~ qz", quality=["ocr", "garbled"]),
                    chunk("f4", "h-f4", 1, 0, "Not approved text"),
                ],
            )

        for name, value in (("COURSES_FILE", courses), ("DATA_DIR", self.data)):
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def start(self):
        app = AppTest.from_file(APP, default_timeout=30)
        app.run()
        self.check(app)
        return app

    def check(self, app):
        self.assertEqual(len(app.exception), 0, app.exception)

    def box(self, app, start):
        return next(b for b in app.selectbox if b.label.startswith(start))

    def click(self, app, label):
        next(b for b in app.button if b.label == label).click().run()
        self.check(app)

    def plain(self, app):
        return [t.value for t in app.text]

    def markdown(self, app):
        return " ".join(str(m.value) for m in (*app.markdown, *app.caption))

    def images(self, app):
        return app.get("image")

    def test_lists_only_approved_files_with_marks_and_counts(self):
        app = self.start()
        files = self.box(app, "File")
        labels = files.options
        self.assertEqual(
            labels,
            [
                "✓ XY101/f1/Notes 1.pdf (3 chunks)",
                "⚠ XY101/f2/Scan 2.pdf (2 chunks)",
                "✓ XY101/f3/Paper 3.pdf (0 chunks)",
            ],
        )
        self.assertIn(
            "**3** files · **6** pages · **1** poorly read pages · **5** chunks",
            self.markdown(app),
        )
        self.assertNotIn("Not approved text", self.plain(app))

    def test_shows_chunks_of_a_page_with_its_picture(self):
        app = self.start()
        text = self.plain(app)
        self.assertIn("Heading: Precipitation", text)
        self.assertIn("Rainfall is measured in mm.", text)
        self.assertNotIn("Runoff follows rainfall.", text)  # that is page 2
        self.assertNotIn("Text from an older version", text)
        self.assertIn("Chunk 1 of 3", self.markdown(app))
        self.assertIn("`f10abcde`", self.markdown(app))  # short ID
        self.assertTrue(any("read well" in s.value for s in app.success))
        self.assertEqual(len(self.images(app)), 1)
        self.assertTrue(any(b.label == "Open the copy on this laptop" for b in app.button))

    def test_document_text_is_never_rendered_as_markdown(self):
        app = self.start()
        self.assertIn(TRICK, self.plain(app))
        self.assertNotIn("example.com", self.markdown(app))

    def test_back_and_next_page(self):
        app = self.start()
        self.click(app, "Next page →")
        self.assertEqual(self.box(app, "Page").value, 2)
        self.assertIn("Runoff follows rainfall.", self.plain(app))
        self.assertNotIn("Rainfall is measured in mm.", self.plain(app))
        self.assertEqual(len(self.images(app)), 1)
        self.click(app, "← Back page")
        self.assertEqual(self.box(app, "Page").value, 1)

    def test_poor_page_is_marked_and_explained(self):
        app = self.start()
        self.box(app, "File").set_value("f2").run()
        self.check(app)
        pages = self.box(app, "Page")
        self.assertEqual(
            pages.options,
            ["Page 1 (1 chunks)", "⚠ Page 2 (1 chunks)"],
        )
        self.click(app, "Next poorly read page")
        self.assertEqual(self.box(app, "Page").value, 2)
        warning = " ".join(w.value for w in app.warning)
        self.assertIn("poorly read", warning)
        self.assertIn("text recognition probably failed", warning)
        self.assertIn("read by text recognition (OCR)", warning)

    def test_filter_keeps_files_with_poor_pages(self):
        app = self.start()
        app.checkbox[0].check().run()
        self.check(app)
        files = self.box(app, "File")
        self.assertEqual(files.options, ["⚠ XY101/f2/Scan 2.pdf (2 chunks)"])
        self.assertEqual(files.value, "f2")

    def test_file_without_chunks_says_how_to_make_them(self):
        app = self.start()
        self.box(app, "File").set_value("f3").run()
        self.check(app)
        self.assertTrue(any(RUN_INDEX in w.value for w in app.warning))

    def test_no_review_file(self):
        self.files.review_csv.unlink()
        app = self.start()
        self.assertTrue(any("No review file yet" in e.value for e in app.error))


class PageImageTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        page_tools.page_image.clear()

    def test_pictures_of_pdf_pages(self):
        pdf = self.folder / "a.pdf"
        make_pdf(pdf, 2)
        first = page_tools.page_image(str(pdf), 1, 1.0)
        second = page_tools.page_image(str(pdf), 2, 1.0)
        self.assertTrue(first.startswith(b"\x89PNG"))
        self.assertTrue(second.startswith(b"\x89PNG"))
        self.assertNotEqual(first, second)
        self.assertIsNone(page_tools.page_image(str(pdf), 3, 1.0))
        self.assertIsNone(page_tools.page_image(str(pdf), 0, 1.0))
        self.assertEqual(page_tools.first_page(str(pdf), 1.0), first)

    def test_other_files(self):
        picture = self.folder / "a.png"
        picture.write_bytes(b"\x89PNG not really")
        self.assertEqual(page_tools.page_image(str(picture), 1, 1.0), b"\x89PNG not really")
        self.assertIsNone(page_tools.page_image(str(picture), 2, 1.0))
        broken = self.folder / "b.pdf"
        broken.write_bytes(b"not a pdf")
        self.assertIsNone(page_tools.page_image(str(broken), 1, 1.0))
        word = self.folder / "c.docx"
        word.write_bytes(b"x")
        self.assertIsNone(page_tools.first_page(str(word), 1.0))


if __name__ == "__main__":
    unittest.main()
