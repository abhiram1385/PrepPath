"""All names, roll numbers, addresses and course text here are invented."""

import unittest

from preppath.ingest import models, privacy
from preppath.ingest.text import ExtractedText

ROLL = models.FLAG_ROLL_NUMBER
NAME = models.FLAG_STUDENT_NAME
GRADED = models.FLAG_GRADED
EMAIL = models.FLAG_EMAIL
SCAN = models.FLAG_UNCHECKED_SCAN
ARCHIVE = models.FLAG_ARCHIVE
UNREADABLE = models.FLAG_UNREADABLE

QUESTION_PAPER = """XX101 Invented Hydraulics
Mid Semester Examination 2025-26
Name: ______________   Roll No: ______________
Name:
Roll Number:
Section:
Maximum Marks: 40        Time: 2 hours
Question   Max Marks   Marks Obtained
1
2
Total
1. A reservoir holds 250000 cubic metres. Find the outflow. [5 marks]
2. Name the method used. Station Name: Imaginary Weir [10 marks]
Assignments are graded by the tutors. Upload them before the due date.
"""

SOLUTION_KEY = """Solutions
Course Name: Invented Hydraulics
Instructor Name: as announced
Q1. Volume = 250000 m3, so Q = 12.345678 m3/s [5 marks]
Marking scheme: 2 marks for the formula, 3 marks for the answer.
Total marks: 40
Loads act at the 1/3 points of the beam. Concrete Grade: M25
"""


def readable(*pages, **options):
    options.setdefault("kind", "pdf")
    return ExtractedText(readable=True, pages=list(pages), **options)


def flags_for_text(*pages):
    return privacy.find_flags("notes.pdf", "Root/notes.pdf", readable(*pages))


def flags_for_name(name, folder="Root"):
    page = readable("Ordinary invented text about channels.")
    return privacy.find_flags(name, f"{folder}/{name}", page)


class NameTest(unittest.TestCase):
    def test_submission_style_names(self):
        for name in (
            "299901_Zed_Example.pdf",
            "Zed_Example_299901.pdf",
            "assignment2-299901.pdf",
            "roll299901.pdf",
            "19901_Zed_Example.pdf",
        ):
            with self.subTest(name=name):
                self.assertEqual(flags_for_name(name), [ROLL])

    def test_folder_name_is_checked(self):
        self.assertEqual(flags_for_name("report.pdf", "Root/299901 Zed"), [ROLL])

    def test_ordinary_names_are_not_flagged(self):
        for name in (
            "XX101_Lecture_05.pdf",
            "Endsem 2023-24.pdf",
            "20250115_notes.pdf",
            "IS 5477 part 2.pdf",
            "Graded Assignment 1.pdf",
            "3f2b8c1a-9d4e-4a7b-8c2d-1e5f6a123456.pdf",
            "notes_3F2B8C1A_9D4E_4A7B_8C2D_ABCDEF123456.pdf",
            "scan_9d4e4a7b8c2da123456f.pdf",
            "IMG_20250115_142530.pdf",
            "Scan_20250115_142530.pdf",
            "Screenshot 2025-01-15 142530.pdf",
        ):
            with self.subTest(name=name):
                self.assertEqual(flags_for_name(name), [])

    def test_roll_number_next_to_a_uuid_is_still_found(self):
        name = "299901_3f2b8c1a-9d4e-4a7b-8c2d-1e5f6a123456.pdf"
        self.assertEqual(flags_for_name(name), [ROLL])

    def test_graded_and_email_names(self):
        self.assertEqual(flags_for_name("Midsem answer sheet.pdf"), [GRADED])
        self.assertEqual(flags_for_name("Quiz_marks_list.pdf"), [GRADED])
        self.assertEqual(flags_for_name("zed@example.com.pdf"), [EMAIL])


class RollNumberTextTest(unittest.TestCase):
    def test_labelled_numbers(self):
        for line in (
            "Roll No: 299901",
            "Roll No. 299901",
            "ROLL NUMBER - 299901",
            "RollNo299901",
            "Roll_No: __299901__",
            "Roll #: 19901",
            "Roll: 299901",
            "Roll Number:\n299901",
            "My roll number is 299901.",
            "Student ID: 299901",
            "Roll No: 299901",
            "Roll No.\nName\n299901\nZed Example",
            "Name\nRoll No\nZed Example\n299901",
        ):
            with self.subTest(line=line):
                self.assertEqual(flags_for_text(line), [ROLL])

    def test_numbers_without_context_are_not_flagged(self):
        table = "Discharge table\n250000\n261500\n272900\n284000\n"
        self.assertEqual(flags_for_text(table), [])
        self.assertEqual(flags_for_text("Roll waves form when Q = 250000."), [])
        self.assertEqual(flags_for_text("Enrollment 250000 261500 272900"), [])

    def test_list_under_a_column_heading(self):
        sheet = "S.No\nRoll No\nScore\n1\n299901\n7\n2\n299902\n9\n3\n299903\n4"
        self.assertEqual(flags_for_text(sheet), [ROLL])
        csv = "serial,roll,score\n1,299901,7\n2,299902,9\n3,299903,4"
        self.assertEqual(flags_for_text(csv), [ROLL])

    def test_every_page_is_checked(self):
        pages = ["Chapter text."] * 30 + ["Roll No: 299901"]
        self.assertEqual(flags_for_text(*pages), [ROLL])


class StudentNameTest(unittest.TestCase):
    def test_filled_fields(self):
        for page in (
            "Name: Zed Example",
            "name : zed example",
            "NAME - ZED EXAMPLE",
            "Name:____Zed____",
            "Name: Z. Example",
            "Student Name: Zed",
            "Student's name: Zed",
            "Name of the Student: Zed Example",
            "Name (in capital letters): ZED EXAMPLE",
            "Date: today.  Name: Zed",
            "Name:\nZed Example\nSection: A",
            "Submitted by: Zed Example",
            "Submitted by\nZed Example\n",
        ):
            with self.subTest(page=page):
                self.assertEqual(flags_for_text(page), [NAME])

    def test_name_and_roll_on_one_line(self):
        self.assertIn(NAME, flags_for_text("Name & Roll No: Zed Example, 299901"))

    def test_blank_fields_and_other_names(self):
        for page in (
            "Name: ______   Roll No: ______",
            "Name:\nRoll Number:\n",
            "Name: ........ Section: ....",
            "Name:\nAnswer All Questions\n",
            "Name: ______ Entry No:",
            "Name: ______ Invigilator signature",
            "Name: any two methods",
            "River Name: Imaginary River",
            "Course Name: Invented Hydraulics",
            "Name of the course: Invented Hydraulics",
            "Name-based indexing is used.",
            "The report must be submitted by Friday.",
        ):
            with self.subTest(page=page):
                self.assertEqual(flags_for_text(page), [])


class GradedAndEmailTest(unittest.TestCase):
    def test_graded_wording(self):
        for page in (
            "Marks Obtained: 18",
            "Marks awarded 4/5",
            "Total score: 18 / 20",
            "Q1 3.5 / 5 pts",
            "Graded\nStudent\n",
            "Graded by: a tutor",
            "Final Grade: B+",
        ):
            with self.subTest(page=page):
                self.assertEqual(flags_for_text(page), [GRADED])

    def test_question_paper_and_solution_key_are_not_flagged(self):
        self.assertEqual(flags_for_text(QUESTION_PAPER), [])
        self.assertEqual(flags_for_text(SOLUTION_KEY), [])

    def test_email_address(self):
        self.assertEqual(flags_for_text("Write to zed.ex@cs.example.ac.in."), [EMAIL])
        self.assertEqual(flags_for_text("{zed, qux}@example.com"), [EMAIL])
        self.assertEqual(flags_for_text("Flow @ 2.5 m/s, see @property"), [])


class UncheckableTest(unittest.TestCase):
    def check(self, extracted):
        return privacy.find_flags("file", "Root/file", extracted)

    def test_scanned_pages(self):
        mixed = readable("Typed page.", "", has_scanned_pages=True)
        self.assertEqual(self.check(mixed), [SCAN])
        image = ExtractedText("image", True, is_scan=True, has_scanned_pages=True)
        self.assertEqual(self.check(image), [SCAN])

    def test_pdf_without_any_text(self):
        self.assertEqual(self.check(readable("", " ")), [SCAN])

    def test_archive_and_unreadable(self):
        self.assertEqual(self.check(ExtractedText("archive", False)), [ARCHIVE])
        self.assertEqual(self.check(ExtractedText("pdf", False)), [UNREADABLE])
        self.assertEqual(self.check(ExtractedText("unsupported", False)), [UNREADABLE])

    def test_archive_name_is_still_checked(self):
        flags = privacy.find_flags(
            "299901_Zed_Example.zip",
            "Root/299901_Zed_Example.zip",
            ExtractedText("archive", False),
        )
        self.assertEqual(flags, [ARCHIVE, ROLL])

    def test_only_codes_are_returned_once_each(self):
        page = "Name: Zed Example\nRoll No: 299901\nzed@example.com\nScore: 4/5"
        self.assertEqual(
            flags_for_text(page, page), sorted([ROLL, NAME, GRADED, EMAIL])
        )


if __name__ == "__main__":
    unittest.main()
