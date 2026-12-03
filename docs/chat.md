# Doubt chat (Phase 3)

The chat runs on your laptop, on the local search index from [indexing.md](indexing.md). Run commands from `C:\PrepPath`.

## 1. Open the chat

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

Pick a course and type a doubt. For each question the app:

1. rewrites a short follow-up ("and its units?") into a full question, using the last few messages;
2. searches only that course's chunks: keyword and meaning search, merged by our own fusion, then re-ordered by a reranker;
3. checks the best reranker score against `REFUSAL_THRESHOLDS` in `preppath/config.py`. Below it, the app says the material does not cover the question and lists the closest pages;
4. otherwise asks the LLM to answer from the top 5 passages only, citing them as [1], [2]. Citations to passages that were not given are removed; an answer with no valid citation becomes a refusal;
5. lists the cited pages with links to the file in Drive. Pages read by text recognition, or with equations and diagrams, come with a note to check the page.

**Hint mode** (the toggle): the first reply is a hint; a button asks for the next step, then the full solution.

**Explaining the answer again** (2026-12-04): when the rewrite in step 1 finds that a follow-up only asks to have the previous answer explained again ("explain that more simply", "give me an example", "I don't understand, step by step"), the search is skipped. The LLM gets the previous answer and the pages it cited, and may rephrase, simplify or give an example from them, citing the same pages; made-up numbers in an example are labelled "Example with made-up numbers". The citation check of step 4 still applies, and the reply carries the note "Explained again from the same pages as the answer above". A follow-up that asks anything new ("how is it reduced?") goes through the search and the refusal check as before. Without the model's rewrite, a short message with words like "simpler", "example" or "don't understand" is treated the same way.

### Answers are off for now

`LLM_ALLOWED = True` in `preppath/config.py` since 2026-12-02, when the owner allowed Gemini (see [evidence.md](evidence.md)). Answers are written only when `GEMINI_API_KEY` is set; without it, or with `LLM_ALLOWED = False`, the app shows the pages that best match the question instead. Search, refusal and links work the same way.

To switch answers on, after that decision:

1. Put a free Gemini API key in `.env` as `GEMINI_API_KEY` (never commit `.env`).
2. Set `LLM_ALLOWED = True`.

The model is `LLM_MODEL` in `config.py`.

## 2. Evaluate it

Close the chat app first: only one program can open the local index at a time.

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_chat run --course CE361
```

It reads two question files in `data/eval/`:

| File | Contents |
|---|---|
| `CE361_questions.csv` | Retrieval questions and the pages that answer them (also used by the model comparison) |
| `CE361_answer_questions.csv` | Answerable questions (file, pages, key points of a good answer) and unanswerable ones (`answerable` = `no`) |

Columns of the answer file: `question`, `answerable` (yes or no), `file` and `pages` (for yes), `also` (other correct places, `file @ pages` separated by `|`), `key_points`, `kind` (for example `near_miss`, `off_topic`, `misuse`), `notes`.

Every question falls into a fixed half, "tune" or "report", decided by a hash of its text. The refusal threshold is chosen on the tune half; every figure in the report is from the report half.

The report, `data/reports/CE361_chat_eval.md`, compares dense, hybrid, and hybrid + reranker search:

| Measure | Meaning |
|---|---|
| Recall@5 | Share of questions with a right page among the top 5 passages |
| MRR | Mean of 1 / rank of the first right passage |
| Refusal threshold | Tuned on the tune half |
| Refusal accuracy | Share of answer-set questions where answering or refusing was right |

Copy the tuned threshold for the setup you use into `REFUSAL_THRESHOLDS`.

### Faithfulness

Only when the LLM is allowed: the run writes `data/eval/CE361_faithfulness.csv` with an answer to each answerable report-half question. Fill the `faithful` column with `yes` (every claim is supported by a cited page) or `no`, then run the command again: the report counts the grades. The file is never overwritten; move it away to generate new answers.

### Checking the question files (Phase 9f)

```powershell
.\.venv\Scripts\python.exe -m streamlit run scripts/eval_check_app.py
```

Also in the laptop admin app under Evaluation → Evaluation questions. Each question is shown with the page it points to (the indexed text and a picture of the page). **Correct**, **Drop** and **Save as to fix** (with a note) write to the CSV at once, in the columns `check` (`ok`, `fix` or `drop`) and `owner_note`. Dropped questions are left out of every evaluation. Questions in your own words can be added at the bottom; they are marked correct. Close the CSV in Excel while using the page.

### PrepPath against plain Gemini (Phase 9f)

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_chat compare --course CE361
```

Both systems answer the report-half questions of the answer set. Plain Gemini gets only the question and the course name, no passages, and may decline ("I cannot answer this"). The code is `preppath/chat/baseline.py`. Measures per system:

| Measure | Meaning |
|---|---|
| Refusal accuracy | Answered when the material answers it, declined when not |
| Right page cited | Share of answered, answerable questions citing a page that answers it (plain Gemini cannot see the pages) |
| Key points covered | Rough check by our code: share of key points with most of their content words (`KEY_POINT_WORD_SHARE`) in the answer |
| Blind grades | Your grades (right, partly, wrong) of `BLIND_PAIRS` answer pairs |

The answers are saved in `data/eval/CE361_comparison.json`; running the command again reuses them and only rebuilds the report (`--again` asks both systems again). The blind sheet is `data/eval/CE361_blind_grades.csv`, with answers A and B in a random order and citation marks and source lists taken out; which system wrote A is in `CE361_blind_key.json`, so do not open that file before grading. Grade on the checking page ("Blind answer pairs"), then run the command again. The report is `data/reports/CE361_comparison.md`. A busy Gemini (503, 429) is asked again after `COMPARE_RETRY_WAITS`.

## Limitations

- The key-point measure matches words, not meaning: an answer that says the same thing in other words scores lower. The blind grades are the real check.
- The index is local. The deployed app has no index until Phase 4.
- Equations in typed PDFs are not read as text (see [indexing.md](indexing.md)), so answers about a formula may cite the right page without quoting it.
- Without the LLM there is no rewriting by the model: a short follow-up is joined to the previous question by a simple rule.
- No login or daily limits yet (Phase 4).
