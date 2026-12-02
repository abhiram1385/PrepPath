import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from preppath import config
from preppath.ingest import models, review
from preppath.ingest.store import Store


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "review" / "C1.csv"
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def add(
        self,
        drive_id="f1",
        name=None,
        sha="h1",
        doc_type="pyq",
        year="2025",
        analysed=True,
    ):
        name = name or f"{drive_id}.pdf"
        remote = models.RemoteFile(
            drive_id, name, f"Course/{name}", "application/pdf", "2025-01-01T00:00:00Z"
        )
        self.store.upsert_remote("C1", remote)
        self.store.mark_downloaded("C1", drive_id, f"raw/{drive_id}.pdf", sha)
        self.predict(drive_id, doc_type, year)
        if analysed:  # privacy checks ran and found nothing
            self.store.save_analysis("C1", models.Analysis(drive_id, sha, True))

    def predict(self, drive_id="f1", doc_type="pyq", year="2025"):
        self.store.save_label(
            "C1",
            models.Label(drive_id, doc_type, "midsem", year, 0.8, reason="invented"),
        )

    def write(self):
        review.write_review_csv(self.store, "C1", self.path)

    def raw(self, path=None):
        """The cells exactly as stored in the file."""
        with open(path or self.path, encoding="utf-8-sig", newline="") as file:
            return list(csv.reader(file))

    def rows(self, path=None):
        header, *records = self.raw(path)
        return {
            row["drive_id"]: row
            for row in (dict(zip(header, record)) for record in records)
        }

    def save(self, records, path=None, encoding="utf-8-sig"):
        with open(path or self.path, "w", encoding=encoding, newline="") as file:
            csv.writer(file).writerows(records)

    def edit(self, drive_id="f1", path=None, **changes):
        """Change cells as the owner would in Excel."""
        header, *records = self.raw(path)
        for record in records:
            if record[header.index("drive_id")] == drive_id:
                for column, value in changes.items():
                    record[header.index(column)] = value
        self.save([header, *records], path)


class ReviewTest(Base):
    def test_new_files_default_to_not_approved(self):
        self.add()
        self.write()
        row = self.rows()["f1"]
        self.assertEqual(row["approved"], "no")
        self.assertEqual((row["doc_type"], row["predicted_doc_type"]), ("pyq", "pyq"))
        self.assertEqual((row["confidence"], row["reason"]), ("0.80", "invented"))
        self.assertIn("id=f1", row["drive_link"])
        self.assertEqual(self.raw()[0], list(review.REVIEW_COLUMNS))
        self.assertTrue(self.path.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertEqual(review.approved_documents(self.path), {})

    def test_analysis_details_are_shown(self):
        self.add("f1", analysed=False)
        self.add("f2", sha="h2")
        self.store.save_analysis(
            "C1",
            models.Analysis(
                "f2",
                "h2",
                True,
                page_count=4,
                is_scan=True,
                duplicate_of="f1",
                near_duplicates=[("f1", 0.91)],
                flags=["roll_number", "email_address"],
            ),
        )
        self.write()
        row = self.rows()["f2"]
        self.assertEqual(row["flags"], "roll_number; email_address")
        self.assertEqual(row["duplicate_of"], "Course/f1.pdf")
        self.assertEqual(row["near_duplicates"], "Course/f1.pdf (0.91)")
        self.assertEqual((row["page_count"], row["scan"]), ("4", "yes"))
        self.assertEqual(self.rows()["f1"]["flags"], "not_checked")

    def test_analysis_of_older_content_is_not_shown_as_current(self):
        self.add()
        self.store.save_analysis("C1", models.Analysis("f1", "older", True))
        self.write()
        self.assertEqual(self.rows()["f1"]["flags"], "not_checked")

    def test_corrections_notes_and_approval_survive(self):
        self.add()
        self.write()
        self.edit(doc_type="solution", approved="yes", notes="checked, twice\nok")
        self.write()
        self.write()
        row = self.rows()["f1"]
        self.assertEqual(row["doc_type"], "solution")
        self.assertEqual(row["notes"], "checked, twice\nok")
        self.assertEqual(review.approved_documents(self.path), {"f1": "h1"})

    def test_untouched_fields_follow_new_predictions_until_approved(self):
        self.add()
        self.write()
        self.edit(doc_type="solution")
        self.predict(doc_type="lab", year="2024")
        self.write()
        row = self.rows()["f1"]
        self.assertEqual((row["doc_type"], row["year"]), ("solution", "2024"))
        self.assertEqual(row["predicted_doc_type"], "lab")

    def test_approved_labels_never_change_by_themselves(self):
        self.add()
        self.write()
        self.edit(approved="yes")
        self.predict(doc_type="lab", year="2024")
        self.write()
        self.write()
        row = self.rows()["f1"]
        self.assertEqual((row["doc_type"], row["year"]), ("pyq", "2025"))
        self.assertEqual(row["owner_edits"], "")

    def test_a_correction_stays_after_the_rules_agree_and_change_again(self):
        self.add()
        self.write()
        self.edit(doc_type="solution")
        for predicted in ("solution", "lab"):
            self.predict(doc_type=predicted)
            self.write()
        self.assertEqual(self.rows()["f1"]["doc_type"], "solution")

    def hand(self, **values):
        row = {"doc_type": "", "exam_type": "", "year": "", "notes": ""}
        return {"f1": {**row, **values}}

    def test_hand_labels_prefill_as_corrections_but_never_approve(self):
        self.add()
        labels = self.hand(doc_type="solution", year="unknown", notes="from sheet")
        review.write_review_csv(self.store, "C1", self.path, labels)
        row = self.rows()["f1"]
        self.assertEqual((row["doc_type"], row["exam_type"]), ("solution", "midsem"))
        self.assertEqual((row["year"], row["predicted_year"]), ("", "2025"))
        self.assertEqual(row["owner_edits"], "doc_type year")
        self.assertEqual((row["approved"], row["notes"]), ("no", "from sheet"))
        # A later rule change does not undo them, and without the sheet they stay.
        self.predict(doc_type="lab", year="2024")
        self.write()
        row = self.rows()["f1"]
        self.assertEqual((row["doc_type"], row["year"]), ("solution", ""))

    def test_review_edits_and_approval_win_over_hand_labels(self):
        self.add("f1")
        self.add("f2", sha="h2")
        self.write()
        self.edit("f1", doc_type="lab", notes="mine")
        self.edit("f2", approved="yes")
        labels = {
            **self.hand(doc_type="solution", exam_type="endsem", notes="sheet"),
            "f2": self.hand(doc_type="solution")["f1"],
        }
        review.write_review_csv(self.store, "C1", self.path, labels)
        rows = self.rows()
        f1 = rows["f1"]
        self.assertEqual((f1["doc_type"], f1["exam_type"]), ("lab", "endsem"))
        self.assertEqual(f1["notes"], "mine")
        self.assertEqual(rows["f2"]["doc_type"], "pyq")

    def test_clearing_a_year_is_a_correction(self):
        self.add()
        self.write()
        self.edit(year="")
        self.write()
        self.assertEqual(self.rows()["f1"]["year"], "")

    def test_changed_content_resets_approval_and_says_why(self):
        self.add()
        self.write()
        self.edit(approved="yes", doc_type="solution")
        self.store.mark_downloaded("C1", "f1", "raw/f1.pdf", "h2")
        self.write()
        row = self.rows()["f1"]
        self.assertEqual((row["approved"], row["sha256"]), ("no", "h2"))
        self.assertEqual(row["doc_type"], "solution")
        self.assertIn("content changed", row["change_note"])
        self.write()
        self.assertIn("content changed", self.rows()["f1"]["change_note"])
        self.edit(approved="yes")
        self.write()
        # The new content has not been privacy-checked, so it cannot count yet.
        self.assertEqual(review.approved_documents(self.path), {})
        self.store.save_analysis("C1", models.Analysis("f1", "h2", True))
        self.write()
        self.assertEqual(self.rows()["f1"]["change_note"], "")
        self.assertEqual(review.approved_documents(self.path), {"f1": "h2"})

    def test_missing_files_keep_edits_but_are_not_approved(self):
        self.add("f1")
        self.add("f2")
        self.write()
        self.edit(approved="yes", notes="keep me", doc_type="solution")
        self.store.mark_removed("C1", {"f2"})
        self.write()
        row = self.rows()["f1"]
        self.assertEqual((row["status"], row["notes"]), ("removed", "keep me"))
        self.assertEqual(row["doc_type"], "solution")
        self.assertEqual(review.approved_documents(self.path), {})
        # The same content comes back, so the approval applies again.
        self.store.mark_downloaded("C1", "f1", "raw/f1.pdf", "h1")
        self.write()
        self.assertEqual(review.approved_documents(self.path), {"f1": "h1"})

    def test_rows_unknown_to_the_database_are_kept(self):
        self.add()
        self.write()
        self.edit(approved="yes")
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.write()
        self.assertEqual(self.rows()["f1"]["status"], "missing")
        self.assertEqual(review.approved_documents(self.path), {})

    def test_formula_like_text_is_escaped_and_restored(self):
        names = ['=HYPERLINK("x")', "+1", "-2", "@cmd", "'=quoted", "  =spaced"]
        for number, name in enumerate(names):
            self.add(f"f{number}", name=name)
        self.add("-id", name="plain.pdf")
        self.write()
        header, *records = self.raw()
        for cell in (cell for record in records for cell in record):
            self.assertFalse(cell.lstrip(" ").startswith(("=", "+", "-", "@")), cell)
        loaded = review.load_review(self.path)
        self.assertEqual(
            [loaded[f"f{n}"]["name"] for n in range(len(names))], names
        )
        self.assertIn("-id", loaded)
        self.edit("f0", notes="'- remember", approved="yes")
        self.write()
        self.write()
        self.assertEqual(review.load_review(self.path)["f0"]["notes"], "- remember")
        self.assertEqual(review.load_review(self.path)["f0"]["name"], names[0])

    def test_excel_rewrites_are_accepted(self):
        self.add()
        self.write()
        self.edit(approved=" YES ", doc_type="PYQ", exam_type="MidSem")
        header, *records = self.raw()
        blank = [""] * len(header)
        # A blank row, plus an empty extra column.
        self.save([[*header, ""], blank, *[[*r, ""] for r in records], blank])
        self.assertEqual(review.approved_documents(self.path), {"f1": "h1"})
        self.write()
        self.assertEqual(len(self.raw()), 2)
        self.assertEqual(self.rows()["f1"]["approved"], "yes")

    def test_empty_approval_means_no(self):
        self.add()
        self.write()
        self.edit(approved="")
        self.assertEqual(review.approved_documents(self.path), {})

    def assert_refused(self, *expected):
        before = self.path.read_bytes()
        for action in (self.write, lambda: review.approved_documents(self.path)):
            with self.assertRaises(review.ReviewFileError) as caught:
                action()
            for text in expected:
                self.assertIn(text, str(caught.exception))
        self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_values_name_the_row_and_change_nothing(self):
        self.add()
        for column, value in (
            ("approved", "maybe"),
            ("doc_type", "poem"),
            ("doc_type", ""),
            ("exam_type", "final"),
            ("year", "2025-26"),
        ):
            with self.subTest(column=column, value=value):
                self.path.unlink(missing_ok=True)
                self.write()
                self.edit(**{column: value})
                self.assert_refused("row 2", column)

    def test_unparseable_files_are_never_overwritten(self):
        self.add()
        self.write()
        header, row = self.raw()
        good = self.path.read_bytes()
        cases = {
            "empty": b"",
            "binary": b"PK\x03\x04\xff\xfe",
            "open quote": good + b'"unfinished,row',
            "semicolons": good.replace(b",", b";"),
        }
        for name, content in cases.items():
            with self.subTest(name):
                self.path.write_bytes(content)
                self.assert_refused("not changed")
        for name, records, expected in (
            ("missing column", [header[1:], row[1:]], "path"),
            ("repeated file", [header, row, row], "rows 2 and 3"),
            ("added column", [[*header, "mine"], [*row, "text"]], "extra column"),
            ("no id", [header, [*row[:-1], ""]], "row 2"),
        ):
            with self.subTest(name):
                self.save(records)
                self.assert_refused(expected)

    def test_locked_file_gives_a_clear_message(self):
        self.add()
        self.write()
        before = self.path.read_bytes()
        self.add("f2")
        with (
            mock.patch("os.replace", side_effect=PermissionError) as replace,
            mock.patch("time.sleep") as sleep,
        ):
            with self.assertRaisesRegex(review.ReviewFileError, "Excel"):
                self.write()
        self.assertEqual(replace.call_count, config.FILE_REPLACE_ATTEMPTS)
        self.assertEqual(sleep.call_count, config.FILE_REPLACE_ATTEMPTS - 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_a_file_held_for_a_moment_is_still_saved(self):
        self.add()
        real_replace = os.replace
        calls = []

        def busy_twice(source, target):
            calls.append(target)
            if len(calls) <= 2:
                raise PermissionError("held by a virus scanner")
            real_replace(source, target)

        with mock.patch("os.replace", busy_twice), mock.patch("time.sleep"):
            self.write()
        self.assertEqual(len(calls), 3)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_approved_documents_needs_the_file(self):
        with self.assertRaises(review.ReviewFileError):
            review.approved_documents(self.path)

    def test_books_and_unchecked_files_never_count_as_approved(self):
        self.add("f1", doc_type="book")
        self.add("f2", sha="h2", analysed=False)
        self.write()
        self.edit("f1", approved="yes")
        self.edit("f2", approved="yes")
        self.assertEqual(review.approved_documents(self.path), {})

    def test_an_older_file_without_the_reviewed_column_is_read(self):
        self.add()
        self.write()
        header, *records = self.raw()
        index = header.index("reviewed")
        older = [[c for i, c in enumerate(r) if i != index] for r in [header, *records]]
        self.save(older)
        self.assertEqual(review.load_review(self.path)["f1"]["reviewed"], "")
        self.write()
        self.assertIn("reviewed", self.raw()[0])


class ReviewDecisionTest(Base):
    def decide(self, drive_id="f1", **changes):
        values = dict(doc_type="pyq", exam_type="midsem", year="2025", approved="yes")
        values.update(changes)
        review.save_review_decision(self.path, drive_id, today="2026-12-02", **values)

    def flag(self, drive_id, *flags, sha="h1"):
        self.store.save_analysis(
            "C1", models.Analysis(drive_id, sha, True, flags=list(flags))
        )
        self.write()

    def test_saving_a_decision_keeps_the_other_rows(self):
        self.add("f1")
        self.add("f2", sha="h2")
        self.write()
        self.edit("f2", notes="keep me")
        self.decide(doc_type="solution", year="unknown", notes="checked")
        rows = self.rows()
        f1 = rows["f1"]
        self.assertEqual((f1["approved"], f1["reviewed"]), ("yes", "2026-12-02"))
        self.assertEqual((f1["doc_type"], f1["year"]), ("solution", ""))
        self.assertEqual(f1["owner_edits"], "doc_type year")
        self.assertEqual(rows["f2"]["notes"], "keep me")
        self.assertEqual(rows["f2"]["reviewed"], "")
        self.assertEqual(review.approved_documents(self.path), {"f1": "h1"})
        # The decision survives the next refresh, and new predictions.
        self.predict(doc_type="lab")
        self.write()
        self.assertEqual(self.rows()["f1"]["doc_type"], "solution")

    def test_keeping_a_file_out_is_a_decision_too(self):
        self.add()
        self.write()
        self.decide(approved="no")
        row = self.rows()["f1"]
        self.assertEqual((row["approved"], row["reviewed"]), ("no", "2026-12-02"))

    def test_a_book_cannot_be_approved(self):
        self.add()
        self.write()
        with self.assertRaisesRegex(review.ReviewFileError, "books stay out"):
            self.decide(doc_type="book")
        self.assertEqual(self.rows()["f1"]["approved"], "no")
        self.decide(doc_type="book", approved="no")  # keeping it out is fine

    def test_unreadable_or_unchecked_files_cannot_be_approved(self):
        self.add("f1")
        self.add("f2", sha="h2", analysed=False)
        self.write()
        self.flag("f1", "unreadable")
        for drive_id in ("f1", "f2"):
            with self.subTest(drive_id=drive_id):
                with self.assertRaisesRegex(review.ReviewFileError, "Not approved"):
                    self.decide(drive_id)
                self.assertEqual(self.rows()[drive_id]["reviewed"], "")

    def test_a_flagged_file_needs_the_owner_to_confirm_a_check(self):
        self.add()
        self.flag("f1", "unchecked_scan", "email_address")
        row = self.rows()["f1"]
        self.assertTrue(review.needs_owner_check(row))
        self.assertEqual(review.approval_blockers(row), [])
        with self.assertRaisesRegex(review.ReviewFileError, "tick the box"):
            self.decide()
        self.decide(checked=True)
        self.assertEqual(review.approved_documents(self.path), {"f1": "h1"})

    def test_invalid_values_change_nothing(self):
        self.add()
        self.write()
        before = self.path.read_bytes()
        for bad in (dict(doc_type="poem"), dict(approved="maybe"), dict(year="25")):
            with self.subTest(**bad), self.assertRaises(review.ReviewFileError):
                self.decide(**bad)
        with self.assertRaises(review.ReviewFileError):
            self.decide("nope")
        self.assertEqual(self.path.read_bytes(), before)

    def test_changed_content_clears_the_review_date(self):
        self.add()
        self.write()
        self.decide()
        self.store.mark_downloaded("C1", "f1", "raw/f1.pdf", "h2")
        self.write()
        row = self.rows()["f1"]
        self.assertEqual((row["approved"], row["reviewed"]), ("no", ""))


class LabelSheetTest(Base):
    def sheet(self, target=100, path=None):
        return review.write_label_sheet(
            self.store, "C1", path or self.path, target=target
        )

    def many(self, count=10):
        for number in range(count):
            self.add(f"f{number}", sha=f"h{number}")

    def test_sheet_is_blind_and_blank(self):
        self.add()
        self.assertEqual(self.sheet(), 1)
        row = self.rows()["f1"]
        self.assertEqual(list(row), list(review.SHEET_COLUMNS))
        for column in ("confidence", "reason", "predicted_doc_type"):
            self.assertNotIn(column, row)
        self.assertEqual(
            [row[c] for c in ("doc_type", "exam_type", "year", "notes")], [""] * 4
        )
        self.assertNotIn("invented", self.path.read_text(encoding="utf-8-sig"))

    def test_exact_duplicates_and_missing_files_are_left_out(self):
        self.add("f1", sha="same")
        self.add("f2", sha="same")
        self.add("f3", sha="h3")
        self.add("f4", sha="h4")
        self.store.mark_removed("C1", {"f1", "f2", "f3"})
        # The analysis decides which copy is kept.
        self.store.save_analysis(
            "C1", models.Analysis("f1", "same", True, duplicate_of="f2")
        )
        self.assertEqual(self.sheet(), 2)
        self.assertEqual(set(self.rows()), {"f2", "f3"})

    def test_sample_is_limited_and_reproducible(self):
        self.many()
        other = self.folder / "again.csv"
        self.assertEqual(self.sheet(4), 4)
        self.assertEqual(self.sheet(4, other), 4)
        self.assertEqual(set(self.rows()), set(self.rows(other)))
        self.assertNotEqual(set(self.rows()), {"f0", "f1", "f2", "f3"})

    def test_rerun_keeps_the_sample_when_files_are_added(self):
        self.many()
        self.sheet(4)
        before = set(self.rows())
        for number in range(10, 30):
            self.add(f"f{number}", sha=f"h{number}")
        self.sheet(4)
        self.assertEqual(set(self.rows()), before)

    def test_rerun_never_loses_typing(self):
        self.many()
        self.sheet(4)
        first, second = sorted(self.rows())[:2]
        self.edit(first, doc_type="Lab", year="unknown", notes="=odd note")
        self.edit(second, notes="only a note")
        self.store.mark_removed("C1", set(self.rows()) ^ {f"f{n}" for n in range(10)})
        self.sheet(1)
        rows = review.load_label_sheet(self.path)
        self.assertEqual(rows[first]["doc_type"], "lab")
        self.assertEqual(rows[first]["year"], "unknown")
        self.assertEqual(rows[first]["notes"], "=odd note")
        self.assertEqual(rows[second]["notes"], "only a note")

    def test_typed_copy_is_preferred_over_a_new_one(self):
        self.add("f2", sha="same")
        self.sheet()
        self.edit("f2", doc_type="lab")
        self.add("f1", sha="same")
        self.assertEqual(self.sheet(), 1)
        self.assertEqual(set(self.rows()), {"f2"})

    def test_saving_one_label_keeps_the_other_rows(self):
        self.many(3)
        self.sheet()
        self.edit("f2", notes="typed earlier")
        review.save_hand_label(self.path, "f1", "Solution", "midsem", "2024", "=note")
        rows = review.load_label_sheet(self.path)
        self.assertEqual(
            [rows["f1"][c] for c in ("doc_type", "exam_type", "year", "notes")],
            ["solution", "midsem", "2024", "=note"],
        )
        self.assertEqual(rows["f2"]["notes"], "typed earlier")
        self.assertEqual(len(rows), 3)

    def test_saving_an_invalid_or_unknown_row_changes_nothing(self):
        self.add()
        self.sheet()
        before = self.path.read_bytes()
        for drive_id, doc_type in (("f1", "poem"), ("nope", "pyq")):
            with self.subTest(drive_id), self.assertRaises(review.ReviewFileError):
                review.save_hand_label(self.path, drive_id, doc_type, "none", "")
        self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_entry_leaves_the_sheet_alone(self):
        self.add()
        self.sheet()
        self.edit(doc_type="poem")
        before = self.path.read_bytes()
        with self.assertRaisesRegex(review.ReviewFileError, "row 2"):
            self.sheet()
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
