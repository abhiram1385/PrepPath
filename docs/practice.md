# Practice, diagnosis and planner (Phase 7)

A student sets the exam date and daily hours, takes a short diagnostic, gets a day-by-day plan, practises with a hint ladder and sees mastery, readiness and the plan change after each answer. Gemini writes the practice questions and the past-paper hints once, on the laptop; our code checks them and the owner approves them. While students use the app, no AI is involved: marking, mastery, the prerequisite trace and the plan are our own code.

Code: `preppath/practice/` (`calc.py` calculator, `questions.py` generated questions, `hints.py` past-paper hints, `mastery.py`, `planner.py`, `publish.py`, `laptop.py` laptop store), `scripts/practice.py` (commands), `scripts/practice_app.py` (review page), and the screens `app/plan_page.py`, `app/practice_page.py`, `app/topics_page.py` (Learn) and `app/study.py` (shared).

## Commands (laptop only)

```powershell
.\.venv\Scripts\python.exe -m scripts.practice generate --course CE361
.\.venv\Scripts\python.exe -m scripts.practice generate --course CE361 --topic darcys-law
.\.venv\Scripts\python.exe -m scripts.practice check --course CE361
.\.venv\Scripts\python.exe -m scripts.practice status --course CE361
.\.venv\Scripts\python.exe -m scripts.practice hints --course CE361
.\.venv\Scripts\python.exe -m streamlit run scripts/practice_app.py
.\.venv\Scripts\python.exe -m scripts.practice publish --course CE361
.\.venv\Scripts\python.exe -m scripts.practice publish --course CE361 --write
```

- `generate` writes `data/practice/<course>/<topic>.json` for every topic without questions: 2 quick multiple-choice questions (`PRACTICE_QUICK_QUESTIONS`) and 2 practice questions (`PRACTICE_QUESTIONS`, numerical where the passages have numbers). The passages are the lesson's (same rules, see [lessons.md](lessons.md)); a topic with too little material gets none (Transpiration). Existing questions are kept except those the owner marked **redo**, which are written again with the owner's notes in the prompt. A question ID is never reused. One Gemini call per topic; it waits and tries again on 503.
- `check` runs our checks again without Gemini; `status` lists every question's decision and notes.
- `hints` writes a hint and a next step for each reviewed past-paper question, grouped by the question's first topic (`data/practice/<course>/pyq_hints/<topic>.json`). The model sees the question and the topic's passages, **never the answer key**.
- `publish` shows what would be written; `--write` writes **all** of the course's question rows to Supabase: the reviewed past-paper questions (with their approved hints) and the approved generated questions, and removes rows no longer approved. It keeps a copy in `data/practice/<course>_published.json` for laptop mode. Needs `supabase/migrations/0004_phase7.sql` and the laptop's secret key ([deploy.md](deploy.md) section 10). `scripts.topics publish` now writes only past-paper rows, without hints: run `scripts.practice publish --write` after it.

## How the questions are checked

Our own code, on every question (`check_question`):

- Citations: at least one, and only passages that exist.
- Multiple choice: 3 to 5 different options, exactly one valid correct option; numbers in the question and the correct option must be in the cited passages (wrong options may be made up). The hint and next step must not contain the correct option.
- Numerical: the model gives the calculation as an expression; `calc.evaluate` computes it and the stated answer must agree within `NUMERIC_TOLERANCE` (2%). Every number in the expression must be in the question, in the cited passages (a formula constant) or in `UNIT_FACTORS` (60, 3600, 1000 …). The answer needs a unit, and the hints must not state it.
- **The calculator** (`calc.py`) is not Python's `eval`: it reads the expression into a syntax tree and allows only numbers, named values, + − × ÷ and powers (capped), and a short list of math functions. Anything else (unknown names, attributes, other functions, very long input) is refused. Generated text is never run as code.

Past-paper hints (`check_hint`): valid citations; numbers must be in the question or the cited passages; the hint must not give away the answer key (its numbers or a TRUE/FALSE verdict).

Failed checks become notes on the review page. First run on CE 361: 74 of 80 generated questions and 38 of 39 hints pass every check (see [evidence.md](evidence.md)).

## Review

`scripts/practice_app.py`: choose **Generated questions** or **Past-paper hints**, then one topic at a time. Each question is shown with its correct option or answer, our calculator's result, the hint ladder, the notes and the passages beside it; each hint with the paper's question and answer key. Decide each one: approve, reject (students never see it) or redo with a note. **Save and next** writes the topic's file. Only approved ones are published.

## What students see

- **Today's plan.** First the exam date and daily hours, then the diagnostic: one quick question per topic (about 10 minutes) with "Not studied yet" as an answer; a right answer starts the topic at mastery 1, anything else at 0. It can be skipped (every topic at 0). Then: readiness, days left, today's tasks (Learn / Practise buttons that open the right page), the coming days, and progress per topic.
  - **Different hours today?** A student can change the hours of today only (0 for a day off); the other days keep the usual hours and the plan moves the rest on. Saved per student (`today_date`, `today_hours`, migration 0005); from the next day on the usual hours apply again.
  - **Want to do more today?** Lists the next day's tasks with the same Open lesson / Practise buttons, for a student with spare time. The plan does not count minutes: it follows what the student learns, so marking a lesson studied or practice answers change the coming days.
- **Learn.** The topics, lessons and past-paper questions (the Phase 5 and 6 page) with an "I've studied this lesson" button: the plan then gives that topic practice time only.
- **Practice.** The topic's approved generated questions first, then its past-paper questions. Hint ladder: hint → next step → full solution (for past papers, the paper's answer). Multiple choice and numericals are marked by our code; past-paper answers are self-marked after the answer is shown (got it / partly / not yet), and those without an answer do not change mastery.
- **Ask.** The doubt chat (Phase 3).
- **Practice → A mock paper** (Phase 8): see [mock.md](mock.md).

## The rules (our own code, values in `config.py`)

- **Mastery** (`mastery.py`): new = 0.7 × old + 0.3 × score (`MASTERY_OLD_WEIGHT`); score 1, 0.5 or 0.
- **Prerequisite trace**: a score below `PASS_SCORE` (0.5) starts it. One quick question on each prerequisite, walking up through the failed ones, until a topic whose prerequisites all pass. That topic is the gap: it is saved as the focus and the plan puts it first, right after its own prerequisites.
- **Readiness**: mean mastery weighted by each topic's PYQ weight.
- **Plan** (`planner.py`): each topic needs between `TOPIC_MIN_MINUTES` (30) and `TOPIC_MAX_MINUTES` (180), more the lower its mastery; `LEARN_SHARE` (40%) of it is the lesson, skipped once the lesson is marked studied. Priority = PYQ weight × (1 − mastery); a topic is as urgent as the most urgent topic that builds on it, and prerequisites always come first. If the days left × daily hours are too few, every topic shrinks toward the minimum; if that is still too much, the lowest-priority topics are dropped (never one a kept topic needs) and the page names them. Days are filled in order up to the daily hours (or the day's own hours, if changed); a task is never split into a piece under `PLAN_MIN_TASK_MINUTES` (15). The plan is made again from the saved data every time the page opens, so it follows every answer.

## Limits

- The checks catch wrong arithmetic, invented numbers and give-away hints. They cannot tell whether a question is well posed, whether its wrong options are plausible, or whether a self-consistent answer uses the wrong formula. This is why the owner reviews every question.
- The diagnostic gives each topic 0 or 1 from a single question: a rough start that practice corrects.
- Self-marking trusts the student.
- A student could write wrong scores into their own rows (row-level security lets them change only their own); it changes only their own plan.
