"""Typed transcripts of handwritten pages: the file format, putting typed pages
in place of parsed ones, and their use by the index pipeline."""

import hashlib
import unittest
from pathlib import Path

from preppath import config
from preppath.index import transcript
from preppath.index.chunk_store import ChunkStore
from preppath.index.models import HEADING, OCR, TEXT, Block, ParsedFile
from preppath.index.parse import score_pages
from preppath.ingest import models, review
from tests.index import test_pipeline as base

GOOD = """<!-- PrepPath transcript
file: C1/notes.pdf
checked: yes
-->

## Page 2

### Q1 (a)

Settlement Sc = Cc H / (1 + e0) log((s0 + ds) / s0) = 0.069 m, that is 69 mm.

Second paragraph
over two lines.
"""


def parsed_file(pages=3):
    """Parsed text on pages 1 and 3; OCR found nothing on page 2 (handwriting)."""
    blocks = [Block(1, TEXT, "Typed question paper about consolidation settlement of clay layers."),
              Block(3, TEXT, "Typed page three about bearing capacity of shallow foundations.")][:pages - 1]
    return ParsedFile("abc", config.PARSER_VERSION, pages, blocks, score_pages(blocks, pages, {2}))


class FormatTest(unittest.TestCase):
    def test_pages_headings_and_paragraphs(self):
        typed = transcript.parse_transcript(GOOD)
        self.assertTrue(typed.checked)
        self.assertEqual(typed.file, "C1/notes.pdf")
        self.assertEqual(list(typed.pages), [2])
        heading, first, second = typed.pages[2]
        self.assertEqual((heading.kind, heading.text, heading.level), (HEADING, "Q1 (a)", 1))
        self.assertEqual(first.kind, TEXT)
        self.assertIn("69 mm", first.text)
        self.assertEqual(second.text, "Second paragraph\nover two lines.")

    def test_unchecked_is_read_but_marked(self):
        self.assertFalse(transcript.parse_transcript(GOOD.replace("checked: yes", "checked: no")).checked)

    def test_bad_files_are_refused_with_a_reason(self):
        for text, reason in (
            ("## Page 1\n\nno header", "header"),
            (GOOD.replace("checked: yes", "checked: maybe"), "checked"),
            (GOOD.replace("checked: yes", ""), "checked"),
            (GOOD.replace("## Page 2", "Page two"), "no '## Page N'"),
            (GOOD.replace("## Page 2", "stray text\n\n## Page 2"), "before the first"),
            (GOOD + "\n## Page 2\n\nagain\n", "twice"),
            (GOOD + "\n## Page 0\n\nzero\n", "invalid"),
            (GOOD + "\n## Page 3\n\n   \n", "empty"),
        ):
            with self.subTest(reason=reason), self.assertRaises(transcript.TranscriptError) as caught:
                transcript.parse_transcript(text)
            self.assertIn(reason, str(caught.exception))


class ApplyTest(unittest.TestCase):
    def test_typed_pages_replace_parsed_ones_and_the_rest_stay(self):
        before = parsed_file()
        self.assertEqual(before.poor_pages(), [2])
        after = transcript.apply(before, transcript.parse_transcript(GOOD))
        self.assertEqual([b.page for b in after.blocks], [1, 2, 2, 2, 3])
        self.assertEqual(after.blocks[0], before.blocks[0])
        self.assertEqual(after.poor_pages(), [])
        self.assertNotIn(OCR, after.pages[1].flags)  # page 2 is typed now, not OCR
        self.assertEqual(len(before.blocks), 2)  # the parse itself is not changed

    def test_pages_beyond_the_file_are_refused(self):
        with self.assertRaises(transcript.TranscriptError):
            transcript.apply(parsed_file(pages=1), transcript.parse_transcript(GOOD))

    def test_a_photo_needs_every_page_typed(self):
        typed = transcript.parse_transcript(GOOD.replace("## Page 2", "## Page 1"), Path("f00d.md"))
        photo = transcript.apply(None, typed)
        self.assertEqual((photo.page_count, photo.sha256), (1, "f00d"))
        with self.assertRaises(transcript.TranscriptError):
            transcript.apply(None, transcript.parse_transcript(GOOD))  # page 1 missing


class PipelineTranscriptTest(unittest.TestCase):
    """The index pipeline with transcripts, on the invented course of test_pipeline."""

    setUp = base.PipelineTest.setUp
    add = base.PipelineTest.add
    decide = base.PipelineTest.decide
    reader = base.PipelineTest.reader
    run_pipeline = base.PipelineTest.run_pipeline

    def write(self, sha, text):
        path = transcript.path_for(sha, self.data / config.TRANSCRIPTS_DIR.name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def sha(self, name):
        return hashlib.sha256((self.data / "raw" / "C1" / name).read_bytes()).hexdigest()

    def chunk_text(self, drive_id):
        with ChunkStore(self.files.database) as chunks:
            return " ".join(c.text for c in chunks.chunks("C1", drive_id))

    def test_a_checked_transcript_is_used_and_reported(self):
        self.write(self.sha("notes.pdf"), GOOD.replace("## Page 2", "## Page 1"))
        summary = self.run_pipeline()
        self.assertIn("69 mm", self.chunk_text("notes"))
        self.assertNotIn("Infiltration", self.chunk_text("notes"))  # page 1 was replaced
        notes = next(f for f in summary.used if f.path == "C1/notes.pdf")
        self.assertEqual(notes.typed_pages, [1])
        report = (self.data / "reports" / "C1_index.md").read_text(encoding="utf-8")
        self.assertIn("C1/notes.pdf: pages 1 typed by hand", report)

    def test_an_unchecked_or_broken_transcript_is_not_used(self):
        for text, reason in ((GOOD.replace("checked: yes", "checked: no").replace("## Page 2", "## Page 1"),
                              "not checked"),
                             ("no header at all", "header")):
            with self.subTest(reason=reason):
                self.write(self.sha("notes.pdf"), text)
                summary = self.run_pipeline()
                self.assertIn("Infiltration", self.chunk_text("notes"))
                notes = next(f for f in summary.used if f.path == "C1/notes.pdf")
                self.assertEqual(notes.typed_pages, [])
                self.assertIn("not used", notes.transcript)

    def test_a_transcript_of_another_version_is_ignored(self):
        self.write("0" * 64, GOOD.replace("## Page 2", "## Page 1"))
        self.run_pipeline()
        self.assertIn("Infiltration", self.chunk_text("notes"))

    def test_a_photo_is_used_only_through_a_checked_transcript(self):
        local = self.data / "raw" / "C1" / "photo.jpg"
        local.write_bytes(b"invented photo")
        sha = hashlib.sha256(local.read_bytes()).hexdigest()
        self.store.upsert_remote("C1", models.RemoteFile(
            "photo", "photo.jpg", "C1/photo.jpg", "image/jpeg", "2025-01-01T00:00:00Z"))
        self.store.mark_downloaded("C1", "photo", "raw/C1/photo.jpg", sha)
        self.store.save_analysis("C1", models.Analysis("photo", sha, True))
        self.store.save_label("C1", models.Label("photo", "pyq", "quiz", "2024"))
        review.write_review_csv(self.store, "C1", self.files.review_csv)
        self.decide("photo", "yes")

        summary = self.run_pipeline()
        self.assertIn("transcript", next(f.skipped for f in summary.skipped if f.path == "C1/photo.jpg"))

        self.write(sha, GOOD.replace("## Page 2", "## Page 1"))
        summary = self.run_pipeline()
        self.assertNotIn("photo", self.read)  # a photo never goes to the PDF parser
        self.assertIn("69 mm", self.chunk_text("photo"))
        self.assertIn("C1/photo.jpg", [f.path for f in summary.used])


if __name__ == "__main__":
    unittest.main()
