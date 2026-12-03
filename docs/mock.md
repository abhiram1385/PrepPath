# Mock papers (Phase 8)

A student takes a timed mock midsem or endsem that follows the real papers' marks, question types and time. Our code marks it, the results show each section and topic, and each topic's score updates mastery, so readiness and Today's plan follow. Gemini writes the questions once, on the laptop; our code checks them, a second Gemini call solves them without the answers, and the owner approves every question. While students take a paper, no AI is involved.

Code: `preppath/mock/` (`blueprint.py` what the papers look like, `questions.py` writing, checks and the independent solve, `marking.py` timing and marking, `publish.py`), `scripts/mock.py` (commands), `scripts/mock_app.py` (review page) and the screen `app/mock_page.py` (inside Practice).

## Commands (laptop only)

```powershell
.\.venv\Scripts\python.exe -m scripts.mock blueprint --course CE361
.\.venv\Scripts\python.exe -m streamlit run scripts/mock_app.py
.\.venv\Scripts\python.exe -m scripts.mock generate --course CE361 --exam midsem
.\.venv\Scripts\python.exe -m scripts.mock generate --course CE361 --exam endsem
.\.venv\Scripts\python.exe -m scripts.mock check --course CE361
.\.venv\Scripts\python.exe -m scripts.mock status --course CE361
.\.venv\Scripts\python.exe -m scripts.mock publish --course CE361
.\.venv\Scripts\python.exe -m scripts.mock publish --course CE361 --write
```

- `blueprint` reads the reviewed past papers' headers and questions and writes `data/mock/<course>/blueprint.json`: the draft scope and a blueprint per exam (`MOCK_EXAMS`). Run again, it keeps the owner's scope (`--replace` drafts it again).
- The owner accepts the scope on the review page (step **Scope**) before anything is generated.
- `generate --exam midsem` writes `data/mock/<course>/<course>-midsem-1.json` (`--number 2` for a second paper): one Gemini call per topic writes that topic's slots, then one call per topic solves them. For an existing paper it writes only the questions marked **redo**, with the owner's notes. It waits and tries again on 503.
- `check` runs our checks and the solver comparison again without Gemini (after a hand correction); `status` lists every question's decision and notes.
- `publish` shows which papers are ready; `--write` writes them to Supabase (`supabase/migrations/0006_phase8.sql`, the laptop's secret key) and keeps a copy in `data/mock/<course>_published.json` for laptop mode.

## The blueprint (our own code)

- **Sections, marks and time** from the paper headers ("Total Marks 70, Duration: 2 hours", "Part-I"). An exam in parts gets one section per part with its own time; the newest paper of each part is the template. On CE 361: midsem 45 marks in 120 min; endsem Part I 20 marks in 60 min, then Part II 70 marks in 120 min (the owner chose one paper with both parts).
- **Question pattern**: each section repeats its template's questions in order with their marks and kind: TRUE/FALSE (answer key TRUE or FALSE), objective with options (several may be correct where the paper says "option(s)"), numerical (in 2 parts from 5 marks, 3 parts from 8, `MOCK_PARTS_MARKS`) or theory (self-marked). Where the file holds only part of a section (endsem 2023 Part II: 20 of 70 marks), the pattern repeats up to the section's marks.
- **Negative marking** where the header says so, on TRUE/FALSE (endsem Part I).
- **Scope**: a topic goes to the exam whose papers gave it most marks; an untested topic goes with its syllabus unit, or the topic before it. The owner confirms or changes it.
- **Topic marks**: each topic's share of the exam's past marks, blended toward equal like the PYQ weights (`PYQ_BLEND_PAPERS`). Slots, largest first, go to topics with the fewest questions of that kind in the section so far, then the furthest below their target marks.
- **Warning** shown on the paper and its results when the exam has fewer than `MOCK_MIN_PAPERS` (3) papers.

## Verified answerable and solvable

1. **Our checks** (`check`): valid citations; the kind and number of parts match the slot; 3 to 5 different options and a valid set of correct ones (exactly one unless the paper allows several; not all); a true statement's numbers and an objective question's numbers are in the cited passages (a false statement may change a number on purpose); every numerical part is recomputed by our restricted calculator (`calc.py`, never Python's `eval`) and must match its stated answer within 2%, using only numbers the question gives, an earlier part's answer, unit factors or constants in the cited passages; a unit for every part; a theory question has a model answer and 2 to 6 marking points; the hint gives nothing away.
2. **The independent solve**: a second call sees the questions without answers, with the same passages, and answers them; our code compares (the same options; each part within 2%). A disagreement is a note: the question may be wrong, ambiguous or not answerable from the material. Theory is self-marked and not solved.

## Review

`scripts/mock_app.py`, step **Questions**: one section at a time; each question with its correct options or parts, our calculator's result, the independent solver's answer, the model answer and marking points, the notes and the passages beside it. Approve, reject or redo with a note. A paper is published only when every question is approved.

## What students see (Practice → A mock paper)

- The papers with marks, time, parts, the rules (negative marking, several correct options, 2% for numbers), the past papers they follow and the few-papers warning. A checkbox confirms the student has the time; the clock starts on **Start the paper**.
- The database records the start time, so leaving or refreshing the page does not stop or reset the clock. Parts run one after another, each with its own time; **Finish Part I and start Part II** moves on early. A countdown refreshes every `MOCK_TIMER_SECONDS`. Answers are saved as the student goes and accepted until a part's end plus `MOCK_GRACE_SECONDS`.
- When time is up or the paper is handed in, the student self-marks any written answer against the model answer and the marking points, then **See my results**.
- Results: total, each part, each topic (weakest first), marks lost to negative marking, every question with the student's answer, the right answer, the solution and the cited pages. Each topic's score (at least 0) updates its mastery once (new = 0.7 × old + 0.3 × score), so readiness and Today's plan follow.

## Marking (our own code, `marking.py`)

- TRUE/FALSE: the marks if right; minus the marks if wrong with negative marking; 0 if blank.
- Options: the marks only for exactly the correct options.
- Numerical: each part's marks within `NUMERIC_TOLERANCE` (2%).
- Theory: got it / partly / not yet = all, half or none of the marks, labelled self-marked.

## Limits

- Each exam rests on one or two papers (the warning says so); the endsem Part II pattern comes from 20 of its 70 marks.
- The checks and the solver catch wrong arithmetic, invented numbers, give-away hints and many wrong keys. Two models can agree on a wrong answer, and neither can judge whether a question is well posed or exam-like: the owner reviews every question.
- Students can read a published paper's answers through the database API before taking it; this only harms their own practice.
- The clock trusts the database's start time, but a student could mark a part finished early in their own row; it changes only their own attempt.
- Written answers are not stored (the self-mark is); they disappear if the page is closed before marking.
