"""Parsing tests. Docling's models are not run here: the label mapping is tested on
documents built by hand, and the cache on a stand-in reader."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem

from preppath import config
from preppath.index import parse
from preppath.index.models import FORMULA, HEADING, TEXT, Block


def prov(page):
    return ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 1))


class BlocksFromDocumentTest(unittest.TestCase):
    def test_labels_pages_and_levels(self):
        doc = DoclingDocument(name="invented")
        doc.add_title("Engineering Hydrology", prov=prov(1))
        doc.add_heading("Infiltration", level=2, prov=prov(1))
        doc.add_text(DocItemLabel.TEXT, "Horton's equation.", prov=prov(2))
        doc.add_list_item("Green-Ampt model", prov=prov(2))
        doc.add_text(DocItemLabel.PAGE_FOOTER, "ce361 Page 2", prov=prov(2))
        doc.add_text(DocItemLabel.FORMULA, "", prov=prov(2))  # empty without enrichment
        doc.add_text(DocItemLabel.FORMULA, "f = fc + (f0 - fc) e^{-kt}", prov=prov(3))
        doc.add_text(DocItemLabel.TEXT, "No position given")
        self.assertEqual(
            parse.blocks_from_document(doc),
            [
                Block(1, HEADING, "Engineering Hydrology", 1),
                Block(1, HEADING, "Infiltration", 2),
                Block(2, TEXT, "Horton's equation."),
                Block(2, TEXT, "Green-Ampt model"),
                Block(3, FORMULA, "f = fc + (f0 - fc) e^{-kt}"),
                Block(3, TEXT, "No position given"),  # stays on the last page seen
            ],
        )


class ParseFileTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.calls = 0

    def reader(self, path):
        self.calls += 1
        blocks = [Block(1, TEXT, "Rainfall is measured with rain gauges " * 4)]
        return blocks, 2, {2}

    def test_parses_scores_pages_and_caches(self):
        parsed, cached = parse.parse_file("x.pdf", "abc", self.folder, self.reader)
        self.assertFalse(cached)
        self.assertEqual(parsed.page_count, 2)
        self.assertEqual([p.flags for p in parsed.pages], [[], ["ocr", "empty"]])
        self.assertEqual(parsed.poor_pages(), [2])

        again, cached = parse.parse_file("x.pdf", "abc", self.folder, self.reader)
        self.assertTrue(cached)
        self.assertEqual(again, parsed)
        self.assertEqual(self.calls, 1)

    def test_new_parser_version_or_damaged_cache_parses_again(self):
        parse.parse_file("x.pdf", "abc", self.folder, self.reader)
        with mock.patch.object(config, "PARSER_VERSION", config.PARSER_VERSION + 1):
            self.assertFalse(parse.parse_file("x.pdf", "abc", self.folder, self.reader)[1])
        (self.folder / "abc.json").write_text("{not json", encoding="utf-8")
        self.assertFalse(parse.parse_file("x.pdf", "abc", self.folder, self.reader)[1])
        self.assertEqual(self.calls, 3)
        json.loads((self.folder / "abc.json").read_text(encoding="utf-8"))

    def test_cached_pages_are_scored_again_with_the_current_check(self):
        parse.parse_file("x.pdf", "abc", self.folder, self.reader)
        cache = self.folder / "abc.json"
        data = json.loads(cache.read_text(encoding="utf-8"))
        data["pages"][0]["flags"] = ["garbled"]  # as an older check might have said
        cache.write_text(json.dumps(data), encoding="utf-8")

        parsed, cached = parse.parse_file("x.pdf", "abc", self.folder, self.reader)
        self.assertTrue(cached)
        self.assertEqual(self.calls, 1)  # no new parse
        self.assertEqual([p.flags for p in parsed.pages], [[], ["ocr", "empty"]])
        saved = json.loads(cache.read_text(encoding="utf-8"))
        self.assertEqual(saved["pages"][0]["flags"], [])

    def test_text_layer_finds_pages_that_need_ocr(self):
        path = self.folder / "two.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), "Typed text on this page. " * 5)
            document.new_page()  # blank, like a scan with no text layer
            document.save(path)
        self.assertEqual(parse.pdf_text_layer(path), (2, {2}))

    def test_mostly_scanned_files_are_read_by_ocr_on_page_images(self):
        self.assertTrue(parse.needs_full_page_ocr(5, {2, 3, 4}))
        self.assertFalse(parse.needs_full_page_ocr(4, {2, 3}))  # half is not most
        self.assertFalse(parse.needs_full_page_ocr(0, set()))

        path = self.folder / "scan.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), "Quiz 2 solutions typed title")
            document.new_page()  # stands in for a handwritten page
            document.new_page()
            document.save(path)
        seen = []

        def fake_ocr(png):
            seen.append(png[:8])
            return ["Q.1 Horton", "  ", "infiltration 二 rate 大二", ""]

        blocks = parse.read_scanned_pdf(path, {2, 3}, ocr=fake_ocr)
        self.assertEqual(len(seen), 2)  # only the pages without text were OCR'd
        self.assertTrue(all(p.startswith(b"\x89PNG") for p in seen))
        self.assertEqual(blocks[0], Block(1, TEXT, "Quiz 2 solutions typed title"))
        self.assertEqual(blocks[1], Block(2, TEXT, "Q.1 Horton\ninfiltration  rate"))
        self.assertEqual([b.page for b in blocks], [1, 2, 3])

    def test_unreadable_pdf_gives_a_clear_error(self):
        path = self.folder / "bad.pdf"
        path.write_bytes(b"not a pdf")
        with self.assertRaises(parse.ParseError):
            parse.pdf_text_layer(path)


if __name__ == "__main__":
    unittest.main()
