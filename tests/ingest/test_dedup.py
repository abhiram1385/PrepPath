import unittest

from preppath import config
from preppath.ingest import dedup
from preppath.ingest.models import Document


def document(drive_id, path, sha256):
    name = path.rsplit("/", 1)[-1]
    return Document(
        "XX101", drive_id, name, path, "application/pdf", "2025-01-01T00:00:00Z",
        sha256=sha256,
    )


def words(start, end):
    """Invented words that never repeat, so every shingle is different."""
    return " ".join(f"word{number}" for number in range(start, end))


def text_with(shingles, start=0):
    return words(start, start + shingles + config.SHINGLE_WORDS - 1)


class ExactDuplicatesTest(unittest.TestCase):
    def test_shortest_path_is_kept_whatever_the_order(self):
        documents = [
            document("a", "Root/Copy of notes.pdf", "h1"),
            document("b", "Root/notes.pdf", "h1"),
            document("c", "Root/old/notes.pdf", "h1"),
        ]
        expected = {"a": "b", "c": "b"}
        self.assertEqual(dedup.exact_duplicates(documents), expected)
        self.assertEqual(dedup.exact_duplicates(documents[::-1]), expected)

    def test_drive_id_breaks_a_tie(self):
        documents = [document("z", "Root/a.pdf", "h1"), document("m", "Root/a.pdf", "h1")]
        self.assertEqual(dedup.exact_duplicates(documents), {"z": "m"})

    def test_different_or_missing_hashes_are_not_duplicates(self):
        documents = [
            document("a", "Root/a.pdf", "h1"),
            document("b", "Root/b.pdf", "h2"),
            document("c", "Root/c.pdf", None),
            document("d", "Root/d.pdf", None),
        ]
        self.assertEqual(dedup.exact_duplicates(documents), {})


class NearDuplicatesTest(unittest.TestCase):
    def test_same_words_match_despite_case_and_punctuation(self):
        original = text_with(50)
        restyled = original.upper().replace(" ", ",\n ")
        result = dedup.near_duplicates({"a": original, "b": restyled})
        self.assertEqual(result, {"a": [("b", 1.0)], "b": [("a", 1.0)]})

    def test_unrelated_texts_are_not_reported(self):
        texts = {"a": text_with(50), "b": text_with(50, start=1000)}
        self.assertEqual(dedup.near_duplicates(texts), {})

    def test_threshold_is_inclusive(self):
        # b holds 80 of a's 100 shingles (0.8); c holds only 79 (0.79).
        result = dedup.near_duplicates({"a": text_with(100), "b": text_with(80)})
        self.assertEqual(result["a"], [("b", config.NEAR_DUPLICATE_SIMILARITY)])
        result = dedup.near_duplicates({"a": text_with(100), "c": text_with(79)})
        self.assertEqual(result, {})

    def test_most_similar_comes_first(self):
        texts = {"a": text_with(100), "b": text_with(85), "c": text_with(95)}
        result = dedup.near_duplicates(texts)
        self.assertEqual(result["a"], [("c", 0.95), ("b", 0.85)])
        self.assertEqual([other for other, _ in result["b"]], ["c", "a"])

    def test_short_texts_are_not_compared(self):
        minimum = config.NEAR_DUPLICATE_MIN_SHINGLES
        short = text_with(minimum - 1)
        self.assertEqual(dedup.near_duplicates({"a": short, "b": short}), {})
        enough = text_with(minimum)
        self.assertEqual(len(dedup.near_duplicates({"a": enough, "b": enough})), 2)

    def test_repeated_watermark_counts_as_short(self):
        watermark = "scanned with an invented app " * 200
        self.assertEqual(dedup.near_duplicates({"a": watermark, "b": watermark}), {})

    def test_empty_input(self):
        self.assertEqual(dedup.near_duplicates({}), {})
        self.assertEqual(dedup.near_duplicates({"a": "", "b": "two words"}), {})


if __name__ == "__main__":
    unittest.main()
