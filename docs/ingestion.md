# Running ingestion (Phase 1)

Everything here stays on your laptop. Nothing is sent to the cloud or to an AI service.

First finish [setup.md](setup.md), including section 4 (`.env`) and section 5 (Google Drive access). Run commands from `C:\PrepPath`.

## 1. Fetch and check

```powershell
.\.venv\Scripts\python.exe -m scripts.ingest run --course CE361
```

A browser opens for Google sign-in the first time. The app is in test mode, so Google may warn that it is unverified; it asks only for read access to Drive.

| Output | Location |
|---|---|
| Downloaded files | `data/raw/CE361/` |
| Data report | `data/reports/CE361.md` |
| Hand-label sheet | `data/labels/CE361_hand_labels.csv` |

Run it again at any time: only new or changed files are downloaded. Add `--offline` to re-check local files without contacting Drive.

## 2. Hand-label, before looking at any predictions

The easiest way is the labelling page. It shows one file at a time with a preview, hides the predictions, and saves each answer immediately:

```powershell
.\.venv\Scripts\python.exe -m streamlit run scripts/label_app.py
```

It opens in your browser at `http://localhost:8501`. Press Ctrl+C in the terminal to stop it. Close the sheet in Excel first, or saving fails.

You can also fill in the sheet in Excel and save it as **CSV UTF-8**. The columns are:

| Column | Values |
|---|---|
| `doc_type` | `lecture_notes`, `slides`, `book`, `pyq`, `assignment`, `solution`, `tutorial`, `lab`, `handout`, `other`, `unknown` |
| `exam_type` | `midsem`, `endsem`, `quiz`, `none`, `unknown` (see below) |
| `year` | First year of the academic year (`2025` for 2025-26), or `unknown` |

`pyq` is a question paper without solutions. Anything containing solutions is `solution`.

`exam_type` means:

- Exam papers and their solutions: the exam they come from (`midsem`, `endsem` or `quiz`).
- Lecture slides and notes: the exam they are for. Material before the mid-sem is `midsem`, after it `endsem`. The rules read this from names such as "Pre midsem" or "Post midsem"; without one they answer `unknown`.
- Everything else (tutorials, assignments, labs, handouts, books): `none`.

## 3. Measure accuracy

```powershell
.\.venv\Scripts\python.exe -m scripts.ingest accuracy --course CE361
```

The result goes to `data/reports/CE361_accuracy.md`. Copy the figures into [evidence.md](evidence.md). If the rules are changed after seeing the mistakes, a new score on the same files is no longer a fair test.

## 4. Review and approve

```powershell
.\.venv\Scripts\python.exe -m scripts.ingest review --course CE361
```

If the hand-label sheet exists, its labels and notes are filled in first and count as your own corrections (listed in `owner_edits`); the rules' answers stay visible in the `predicted_*` columns. Anything you change in the review file, or a row you approved, wins over the sheet. Nothing is approved automatically.

Then open the review page. It shows one file at a time with a preview, its privacy flags in plain words and the rules' guess, and saves each decision immediately:

```powershell
.\.venv\Scripts\python.exe -m streamlit run scripts/review_app.py
```

Close `CE361.csv` in Excel first, or saving fails. The page refuses to approve:

- books, unreadable files, and content that has not been privacy-checked;
- a flagged file, until you tick that you opened it and found no private details.

You can also edit `data/review/CE361.csv` in Excel: correct `doc_type`, `exam_type` and `year`, set `approved` to `yes` or `no`, and use `notes` freely. Running the command again keeps your edits. If a file's content changes, its approval is reset to `no`. Books, unreadable and unchecked files never count as approved, even if marked `yes` in the CSV.

Keep books and student submissions at `no`.

## One command for all of it (Phase 9)

```powershell
.\.venv\Scripts\python.exe -m scripts.pipeline run --course CE361
.\.venv\Scripts\python.exe -m scripts.pipeline status --course CE361
```

`scripts.pipeline` runs four steps in order and remembers where it stopped (`data/pipeline/<course>.json`):

1. **fetch**: the same as `scripts.ingest run` (`--offline` skips Drive).
2. **review**: refreshes the review file (your decisions are kept; a file whose content changed goes back to "not reviewed") and **stops** until every downloaded file has a saved decision and at least one is approved. Review them on the admin app (`python -m streamlit run scripts/admin_app.py`, **Approve files and correct labels**), then run the same command again: it starts at review, without fetching again.
3. **index**: the same as `scripts.index run` (parses are cached, so a rerun only does new or changed files).
4. **upload**: the same as `scripts.upload_index run`. Only approved files; scans and privacy-flagged files stay out unless you add `--include-scans` / `--include-flagged`; nothing leaves the laptop unless you add `--permission-confirmed`. A real upload removes from the cloud any file of the course that is not allowed, so pass the same options as last time: CE 361 needs `--include-flagged` (your decision on the two course handouts flagged only for printed email addresses).

A step that fails stops the run, and the next run starts at that step (`--from fetch|review|index|upload` chooses the step). A problem with one file does not stop a step: every problem, file by file, and what to do next are in `data/reports/<course>_pipeline.md`. Close the chat app first: only one program can open the local index at a time.

The one command skips the blind hand labels of section 2. To measure classification accuracy for a new course, run section 1 and fill the label sheet before the first pipeline run writes the review file.

## Adding a course

Add an entry to `data/courses.local.json`, then run `scripts.pipeline run --course <code>` (or the separate commands above) with its code:

```json
{"code": "XY101", "name": "Course name", "drive_folders": ["https://drive.google.com/drive/folders/..."]}
```

## Known limitations

- **Run on one course only (CE 361, 63 files).** Tests use a pretend Drive and invented documents.
- **Unflagged does not mean safe.** Handwriting, pictures, and names without a label such as "Name:" are missed.
- **False alarms are likely.** Instructor email addresses flag handouts, and any 6-digit number in a file name counts as a roll number.
- The classification rules and similarity thresholds are untuned starting values.
- A shortcut is followed even if it points outside the course folder.
- A chapter contained in a whole textbook is not detected as a near-duplicate.
- While any folder cannot be listed, files removed from Drive are not detected.
- Files removed from Drive stay on the laptop; nothing is deleted automatically.
- Google Sheets, Forms and similar are reported, not downloaded. Google limits exports to 10 MB.
- The LLM classification fallback is not implemented.
