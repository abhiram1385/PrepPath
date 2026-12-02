import unittest
from unittest import mock

from preppath import config
from preppath.index import chunker
from preppath.index.models import HEADING, TEXT, Block, PageQuality, ParsedFile


def source(doc_type="lecture_notes", sha="h1"):
    return chunker.Source("C1", "f1", sha, "C1/Notes/a.pdf", "a.pdf", doc_type, "midsem", "2025")


def parsed(*blocks, pages=None):
    numbers = sorted({b.page for b in blocks})
    quality = pages or [PageQuality(n, 100, 1.0, 0.0) for n in numbers]
    return ParsedFile("h1", 1, max(numbers, default=0), list(blocks), quality)


def sentence(n, words=12):
    return " ".join(f"word{n}x{i}" for i in range(words)) + "."


class SplitTextTest(unittest.TestCase):
    def test_short_text_is_one_part(self):
        self.assertEqual(chunker.split_text("  abc  ", 10), ["abc"])
        self.assertEqual(chunker.split_text("", 10), [])

    def test_cuts_at_paragraph_then_sentence_then_space(self):
        text = "First para here.\n\nSecond para is longer than that."
        self.assertEqual(
            chunker.split_text(text, 30),
            ["First para here.", "Second para is longer than", "that."],
        )
        text = "One two three. Four five six seven. Eight."
        self.assertEqual(chunker.split_text(text, 20)[0], "One two three.")

    def test_never_drops_text_and_respects_the_limit(self):
        text = " ".join(sentence(n) for n in range(40)) + " " + "x" * 50
        parts = chunker.split_text(text, 120)
        self.assertTrue(all(len(p) <= 120 for p in parts))
        self.assertEqual("".join(parts).replace(" ", ""), text.replace(" ", ""))


class ChunkFileTest(unittest.TestCase):
    def test_chunks_never_cross_pages_and_keep_the_page(self):
        result = chunker.chunk_file(
            parsed(
                Block(1, HEADING, "Precipitation", 1),
                Block(1, TEXT, sentence(1, 40)),
                Block(2, TEXT, sentence(2, 40)),
            ),
            source(),
        )
        self.assertEqual([c.page for c in result], [1, 2])
        self.assertEqual([c.position for c in result], [0, 1])
        # The heading of page 1 still applies to the text on page 2.
        self.assertEqual([c.heading for c in result], ["Precipitation"] * 2)
        self.assertEqual(result[0].course_code, "C1")
        self.assertEqual(result[0].exam_type, "midsem")

    def test_heading_path_follows_levels(self):
        result = chunker.chunk_file(
            parsed(
                Block(1, HEADING, "Runoff", 1),
                Block(1, HEADING, "Unit hydrograph", 2),
                Block(1, TEXT, sentence(1, 40)),
                Block(1, HEADING, "S-curve", 2),
                Block(1, TEXT, sentence(2, 40)),
            ),
            source(),
        )
        self.assertEqual(
            [c.heading for c in result],
            ["Runoff > Unit hydrograph", "Runoff > S-curve"],
        )
        self.assertIn("Unit hydrograph\nRunoff > Unit hydrograph"[:15], result[0].embedding_text())

    def test_slides_give_one_chunk_per_slide_titled_by_its_heading(self):
        result = chunker.chunk_file(
            parsed(
                Block(1, HEADING, "Infiltration", 1),
                Block(1, TEXT, "Horton's equation"),
                Block(1, TEXT, "Philip's equation"),
                Block(2, TEXT, "Green-Ampt model"),
                Block(3, HEADING, "Summary", 1),
            ),
            source("slides"),
        )
        self.assertEqual(
            [(c.page, c.heading, c.text) for c in result],
            [
                (1, "Infiltration", "Horton's equation\nPhilip's equation"),
                (2, "Infiltration", "Green-Ampt model"),  # no title: carried over
                (3, "", "Summary"),  # a title-only slide keeps its title as text
            ],
        )

    def test_long_sections_are_split_and_small_ones_joined_on_the_same_page(self):
        with mock.patch.object(config, "CHUNK_MAX_CHARS", 300), mock.patch.object(
            config, "CHUNK_MIN_CHARS", 100
        ):
            result = chunker.chunk_file(
                parsed(
                    Block(1, TEXT, " ".join(sentence(n) for n in range(5))),
                    Block(1, HEADING, "Tiny", 1),
                    Block(1, TEXT, "Short note."),
                    Block(2, TEXT, "Alone on page two."),
                ),
                source(),
            )
        self.assertTrue(all(len(c.text) <= 300 for c in result))
        self.assertTrue(result[-2].text.endswith("Tiny\nShort note."))
        self.assertEqual(result[-1].text, "Alone on page two.")  # not joined across pages
        self.assertEqual(result[-1].page, 2)

    def test_page_quality_flags_are_copied(self):
        pages = [PageQuality(1, 10, 0.1, 0.3, ["ocr", "garbled"])]
        result = chunker.chunk_file(parsed(Block(1, TEXT, "zz qq"), pages=pages), source())
        self.assertEqual(result[0].quality, ["ocr", "garbled"])

    def test_ids_are_stable_and_change_with_content(self):
        blocks = (Block(1, TEXT, sentence(1, 40)),)
        first = chunker.chunk_file(parsed(*blocks), source())[0].chunk_id
        again = chunker.chunk_file(parsed(*blocks), source())[0].chunk_id
        changed = chunker.chunk_file(parsed(*blocks), source(sha="h2"))[0].chunk_id
        self.assertEqual(first, again)
        self.assertNotEqual(first, changed)

    def test_empty_file_has_no_chunks(self):
        self.assertEqual(chunker.chunk_file(parsed(), source()), [])


if __name__ == "__main__":
    unittest.main()
