import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import docx
import pptx
import pymupdf

from preppath.ingest import text

SENTENCE = "The unit hydrograph describes the runoff response of a catchment."


class ExtractTextTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def pdf(self, name, pages, **save_options):
        """pages: a string for a text page, None for a picture-only page."""
        path = self.folder / name
        document = pymupdf.open()
        for content in pages:
            page = document.new_page()
            if content is None:
                picture = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 20, 20), False)
                picture.clear_with(128)
                page.insert_image(pymupdf.Rect(0, 0, 200, 200), pixmap=picture)
            else:
                page.insert_text((50, 72), content)
        document.save(path, **save_options)
        document.close()
        return path

    def test_text_pdf(self):
        result = text.extract_text(self.pdf("a.pdf", [SENTENCE, SENTENCE]))
        self.assertTrue(result.readable)
        self.assertEqual(result.page_count, 2)
        self.assertFalse(result.is_scan)
        self.assertIn("unit hydrograph", result.first_pages(1))

    def test_scanned_pdf(self):
        result = text.extract_text(self.pdf("a.pdf", [None, None]))
        self.assertTrue(result.is_scan)
        self.assertTrue(result.has_scanned_pages)

    def test_mostly_text_pdf_with_one_scanned_page(self):
        result = text.extract_text(self.pdf("a.pdf", [SENTENCE, SENTENCE, None]))
        self.assertFalse(result.is_scan)
        self.assertTrue(result.has_scanned_pages)

    def test_password_protected_pdf(self):
        path = self.pdf(
            "a.pdf",
            [SENTENCE],
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw="secret",
            owner_pw="owner",
        )
        result = text.extract_text(path)
        self.assertFalse(result.readable)
        self.assertEqual(result.error, "password protected")

    def test_broken_pdf_is_reported_not_raised(self):
        path = self.folder / "broken.pdf"
        path.write_bytes(b"this is not a pdf")
        result = text.extract_text(path)
        self.assertFalse(result.readable)
        self.assertTrue(result.error)

    def test_docx(self):
        path = self.folder / "a.docx"
        document = docx.Document()
        document.add_paragraph(SENTENCE)
        document.add_table(rows=1, cols=1).cell(0, 0).text = "table words"
        document.save(str(path))
        result = text.extract_text(path)
        self.assertIn("unit hydrograph", result.pages[0])
        self.assertIn("table words", result.pages[0])

    def test_pptx(self):
        path = self.folder / "a.pptx"
        deck = pptx.Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = "Infiltration"
        deck.save(str(path))
        result = text.extract_text(path)
        self.assertEqual(result.page_count, 1)
        self.assertIn("Infiltration", result.pages[0])
        self.assertFalse(result.is_scan)

    def test_pdf_comments_and_form_fields_are_read(self):
        path = self.folder / "a.pdf"
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((50, 72), SENTENCE)
        page.add_text_annot((50, 200), "comment words")
        field = pymupdf.Widget()
        field.field_name = "who"
        field.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        field.field_value = "field words"
        field.rect = pymupdf.Rect(50, 300, 250, 320)
        page.add_widget(field)
        document.save(path)
        document.close()
        read = text.extract_text(path).pages[0]
        self.assertIn("comment words", read)
        self.assertIn("field words", read)

    def test_page_of_drawn_lines_counts_as_scanned(self):
        path = self.folder / "a.pdf"
        document = pymupdf.open()
        page = document.new_page()
        for y in range(60):
            page.draw_line((50, 50 + 5 * y), (200, 52 + 5 * y))
        document.save(path)
        document.close()
        self.assertTrue(text.extract_text(path).has_scanned_pages)

    def test_docx_footer_slide_notes_and_grouped_shapes_are_read(self):
        word = self.folder / "a.docx"
        document = docx.Document()
        document.sections[0].footer.paragraphs[0].text = "footer words"
        document.save(str(word))
        self.assertIn("footer words", text.extract_text(word).pages[0])

        slides = self.folder / "a.pptx"
        deck = pptx.Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        group = slide.shapes.add_group_shape()
        group.shapes.add_textbox(0, 0, 100, 100).text_frame.text = "grouped words"
        slide.notes_slide.notes_text_frame.text = "note words"
        deck.save(str(slides))
        read = text.extract_text(slides).pages[0]
        self.assertIn("grouped words", read)
        self.assertIn("note words", read)

    def test_failed_reads_are_not_cached(self):
        path = self.folder / "broken.pdf"
        path.write_bytes(b"this is not a pdf")
        cache = self.folder / "cache"
        self.assertFalse(text.load_text(path, "hash2", cache).readable)
        self.assertFalse(cache.exists())

    def test_image_archive_and_unknown_types(self):
        image = self.folder / "a.JPG"
        image.write_bytes(b"x")
        archive = self.folder / "a.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("inside.txt", "x")
        unknown = self.folder / "a.xyz"
        unknown.write_bytes(b"x")
        self.assertTrue(text.extract_text(image).is_scan)
        self.assertEqual(text.extract_text(archive).kind, "archive")
        self.assertFalse(text.extract_text(archive).readable)
        self.assertEqual(text.extract_text(unknown).kind, "unsupported")

    def test_second_load_uses_the_cache(self):
        path = self.pdf("a.pdf", [SENTENCE])
        cache = self.folder / "cache"
        first = text.load_text(path, "hash1", cache)
        with mock.patch.object(text, "extract_text") as reread:
            self.assertEqual(text.load_text(path, "hash1", cache), first)
            reread.assert_not_called()


if __name__ == "__main__":
    unittest.main()
