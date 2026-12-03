# Lessons (Phase 6)

Each reviewed topic gets a lesson written by Gemini from the course's own pages. Every point cites the pages it rests on, our own code checks it, and students see it only after the owner approves it. Code: `preppath/lessons/` (passages, generation and checks, publishing), `scripts/lessons.py` (commands), `scripts/lessons_app.py` (review page), `app/lesson_view.py` (how a lesson is shown) and the Topics page.

## Commands (laptop only)

```powershell
.\.venv\Scripts\python.exe -m scripts.lessons generate --course CE361
.\.venv\Scripts\python.exe -m scripts.lessons generate --course CE361 --topic darcys-law
.\.venv\Scripts\python.exe -m scripts.lessons check --course CE361
.\.venv\Scripts\python.exe -m scripts.lessons status --course CE361
.\.venv\Scripts\python.exe -m streamlit run scripts/lessons_app.py
.\.venv\Scripts\python.exe -m scripts.lessons publish --course CE361
.\.venv\Scripts\python.exe -m scripts.lessons publish --course CE361 --write
```

- `generate` writes `data/lessons/<course>/<topic>.detailed.json` for every topic without one. An existing lesson is kept unless the owner marked it **redo** (the owner's note then goes into the prompt) or `--replace` is given (this loses the owner's review). It needs the reviewed topic graph, the chunk tags (`scripts.topics tag`), `QDRANT_URL` and `GEMINI_API_KEY`. It is one Gemini call per topic and waits and tries again when Gemini is busy (503).
- `check` runs our checks again on the saved lessons without Gemini (after the checks change). The owner's decisions are kept.
- `publish` shows how many lessons are approved; `--write` writes them to Supabase (needs `supabase/migrations/0003_phase6.sql` and the laptop's secret key, see [deploy.md](deploy.md) section 9) and keeps a copy in `data/lessons/<course>_published.json` for laptop mode.

## How a lesson is made

1. **Passages** (`passages.py`, no LLM). A topic's passages are its tagged chunks that the deployed chat can cite (the chunks in Qdrant Cloud), so every citation opens a page students can reach. Teaching material (slides, notes) comes first, newest year first, then worked material (tutorials, solutions, past papers) for the solved example. The best-matching chunks are kept, up to `LESSON_TEACHING_PASSAGES`, `LESSON_WORKED_PASSAGES` and `LESSON_PASSAGE_CHARS` in `config.py`. With fewer than `LESSON_MIN_CHARS` characters, no lesson is written and the note says why (Transpiration: 26 characters).
2. **Generation** (`lesson.py`). One JSON reply per lesson: why it matters, explanation, formulas (symbols, assumptions), a solved example (only one worked in the passages, else none), a quick check (2 or 3 questions with answers), where the sources differ, and what the material does not cover. Every point lists the passage numbers it rests on. Prerequisites come from the reviewed graph, not the LLM. The passages are quoted as data, not instructions.
3. **Checks** (our own code). Every point cites at least one passage and only passages that exist; every number in the lesson (except whole numbers up to 10) appears in the passages it cites, counting each passage's label (file, page, year); explanation and why-it-matters are not empty; no formulas needs a note saying the material has none. Failed checks become notes for the owner.
4. **Review** (`scripts/lessons_app.py`). One lesson at a time, shown as students will see it, with the passages given to the model beside it. Approve, reject (students never see it) or redo with a note.

## What the checks cannot catch

The checks catch invented numbers and missing or wrong citation numbers. They cannot tell whether a cited passage really says what the point claims, or whether the lesson left out the topic's central idea. The first Darcy's law lesson passed every check but had no Darcy's law equation: the equation is an image on the slides, so its text never reached the index. The prompt now tells the model to name such gaps under "Not in the course material" instead of supplying the formula from memory. This is why the owner reviews every lesson, with the passages beside it.
