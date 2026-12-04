# Adding a course

From a Drive folder to a course students can study on the deployed app. The steps are the ones CE 351 Foundation Design went through on 2026-12-03 and 04 ([evidence.md](evidence.md), "Phase 9: second course"). Each step links to the guide with the details.

Everything runs on the laptop from `C:\PrepPath`, in PowerShell. Replace `XY101` with the course code. Close every Streamlit page that uses the local index (the chat, the chunk viewer, the admin app) before a command that indexes: only one program can open the local index at a time.

## Before you start

- **Permission.** The instructor's agreement to use the course material, recorded in [evidence.md](evidence.md) ("Permissions"). Books, IS codes and student submissions never go in, whatever the folder holds.
- **Setup done once:** [setup.md](setup.md) (Python, `.env`, Google Drive access) and [deploy.md](deploy.md) (Supabase with every migration run, Qdrant Cloud, the laptop's `SUPABASE_SECRET_KEY`, `GEMINI_API_KEY`, `QDRANT_URL` and `QDRANT_API_KEY` in `.env`). A new course needs no new migration and no new secret.
- **Time.** About one working day of the owner's attention, spread over two days because of the Gemini free limit: indexing takes 30 to 50 minutes, tagging 10 to 25, and every Gemini step can stop at the daily limit and go on the next day.

## 1. Name the course

Add it to `data/courses.local.json` (not in Git: the Drive links stay on the laptop). Several folders are allowed, for example two years' offerings.

```json
{"courses": [
  {"code": "XY101", "name": "Course name", "drive_folders": ["https://drive.google.com/drive/folders/..."]}
]}
```

The code is the course's name in every file and table: letters and digits, no space.

## 2. Fetch, review, index and upload: one command

```powershell
.\.venv\Scripts\python.exe -m scripts.pipeline run --course XY101
```

It fetches from Drive and checks the files, then **stops at the review**. Review every file in the laptop admin app:

```powershell
.\.venv\Scripts\python.exe -m streamlit run scripts/admin_app.py
```

**Files → Approve files and correct labels**: one file at a time, with a preview and privacy flags. Approve teaching material, past papers and their solutions; keep out books, IS codes, student work and anything with private details. Correct the type, exam and year where the guess is wrong. Then run the same command again: it indexes the approved files and uploads them to Qdrant Cloud.

```powershell
.\.venv\Scripts\python.exe -m scripts.pipeline run --course XY101 --permission-confirmed
.\.venv\Scripts\python.exe -m scripts.pipeline status --course XY101
```

- Without `--permission-confirmed` the upload is a dry run: it writes `data/reports/XY101_cloud_upload.md` (what would go up) and nothing leaves the laptop. After a dry run, upload with `--from upload --permission-confirmed`. Scanned or handwritten files and privacy-flagged files stay out of the cloud unless you add `--include-scans` / `--include-flagged` after looking at them. Pass the same options every time: a real upload removes from the cloud any file of the course the options no longer allow.
- A problem with one file does not stop the run; every problem, file by file, is in `data/reports/XY101_pipeline.md`. After a failure the next run starts where it stopped.
- Details: [ingestion.md](ingestion.md) (fetch and review), [indexing.md](indexing.md) (parsing and the index).

**Check the pages.** **Files → Chunks of a parsed file** (or `scripts/chunks_app.py`) shows each page next to the text taken from it. Handwriting is read badly by text recognition: type out the pages that matter (solution keys, quiz answers) as transcripts and check them on **Files → Typed transcripts of handwriting**, then index again with `--from index` ([indexing.md](indexing.md), section 2b).

## 3. Topics and past papers

```powershell
.\.venv\Scripts\python.exe -m scripts.topics draft --course XY101
```

Gemini drafts the topics and prerequisites from the handout and the slide headings. Review them on the admin app (**Course content → Topics and PYQ tags**): names, units, prerequisites, lecture files; tick **Reviewed**. Then:

```powershell
.\.venv\Scripts\python.exe -m scripts.topics check --course XY101
.\.venv\Scripts\python.exe -m scripts.topics tag --course XY101
.\.venv\Scripts\python.exe -m scripts.topics papers --course XY101
```

- `check` must show no problems and a study order.
- `tag` labels every chunk with its topic (locally and in Qdrant Cloud). Spot-check the sheet it writes.
- `papers` splits the typed past papers (and checked transcripts) into questions in `data/topics/XY101_questions.csv`. Read every row, fix marks, type and topics, and write `yes` in `reviewed`.

```powershell
.\.venv\Scripts\python.exe -m scripts.topics weights --course XY101
.\.venv\Scripts\python.exe -m scripts.topics coverage --course XY101
.\.venv\Scripts\python.exe -m scripts.topics publish --course XY101 --write
```

Details: [topics.md](topics.md). Students now see the course on **Learn** with its topics, PYQ weights and coverage, and Ask answers questions about the course's topics and past-paper marks from them.

## 4. Lessons

```powershell
.\.venv\Scripts\python.exe -m scripts.lessons generate --course XY101
```

One lesson per topic, written by Gemini from the course's own pages and checked by our code. Review each on the admin app (**Course content → Lessons**): approve, reject or redo with a note. Then:

```powershell
.\.venv\Scripts\python.exe -m scripts.lessons publish --course XY101 --write
```

Details: [lessons.md](lessons.md).

## 5. Practice questions and past-paper hints

```powershell
.\.venv\Scripts\python.exe -m scripts.practice generate --course XY101
.\.venv\Scripts\python.exe -m scripts.practice hints --course XY101
```

Review on the admin app (**Course content → Practice questions and hints**): every generated question with our calculator's result, every hint with the paper's answer key. Then:

```powershell
.\.venv\Scripts\python.exe -m scripts.practice publish --course XY101 --write
```

Run this after `scripts.topics publish --write`: it writes all of the course's question rows. Details: [practice.md](practice.md).

## 6. Mock papers

```powershell
.\.venv\Scripts\python.exe -m scripts.mock blueprint --course XY101
```

Accept or change the scope on the admin app (**Course content → Mock papers**, step **Scope**), then:

```powershell
.\.venv\Scripts\python.exe -m scripts.mock generate --course XY101 --exam midsem
.\.venv\Scripts\python.exe -m scripts.mock generate --course XY101 --exam endsem
```

Review every question (same page, step **Questions**). Read the numerical ones yourself: the checks catch wrong numbers, not confused wording or a copied past paper. Then:

```powershell
.\.venv\Scripts\python.exe -m scripts.mock publish --course XY101 --write
```

An exam with no past paper gets no mock paper (CE 351 has no endsem paper). Details: [mock.md](mock.md).

## 7. Check it on the deployed app

No push is needed: the app reads the course from Qdrant Cloud and Supabase. Reboot the app once (share.streamlit.io, the app's **⋮** menu, **Reboot**): Ask reads its list of courses from Qdrant Cloud only when the app starts. Then log in and pick the course on each page:

- **Today's plan:** set an exam date and hours, take the diagnostic, see the plan.
- **Learn:** topics in study order; open a lesson.
- **Practice:** a question with its hint ladder; **A mock paper**, started and handed in.
- **Ask:** a question the slides answer (with Drive links), "which topic comes most in exams?", a follow-up, and an off-topic question (declined).
- **Admin → Published content:** the course's counts.

Record what you checked in [evidence.md](evidence.md), and add the course to the status in `README.md` and `CLAUDE.md`.

## Optional: measure it

- Evaluation questions for the chat: `data/eval/XY101_questions.csv` and `XY101_answer_questions.csv`, checked on **Evaluation → Evaluation questions**, then `scripts.evaluate_chat run` and `compare` ([chat.md](chat.md), section 2).
- Student-style conversations: `data/eval/XY101_student_chats.json`, then `scripts.evaluate_chat chats --course XY101 --label first`.

## What CE 351 needed beyond these steps

CE 351 was the test of this guide. It needed three code changes, all now part of the code, so a third course should need none:

- typed transcripts of handwriting (CE 351's solution keys and quizzes were handwritten);
- the topic draft accepting lecture keys written with their file name ("F5 L2, L3.pdf");
- past-paper splitting reading checked transcripts.

A course whose material is mostly handwriting still needs many transcripts, typed by hand: the code supports them, but somebody has to type them.
