# Doubt chat (Phase 3)

The chat runs on your laptop, on the local search index from [indexing.md](indexing.md). Run commands from `C:\PrepPath`.

## 1. Open the chat

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

Pick a course and type a doubt. For each question the app:

1. rewrites a short follow-up ("and its units?") into a full question, using the last few messages;
2. searches only that course's chunks: keyword and meaning search, merged by our own fusion, then re-ordered by a reranker. The best `CHAT_PASSAGES` (8) go to the model;
3. adds the pages of the previous answer (up to `CHAT_PREVIOUS_PASSAGES`) and the previous answer itself, so a follow-up can build on it, the conversation before it (the last `CHAT_ANSWER_HISTORY_TURNS` = 6 messages, three questions and answers, each cut to `CHAT_HISTORY_CHARS`), and PrepPath's **course facts** (below). Error replies ("the AI service is busy") are left out of the conversation, so the thread goes on from the last real answer;
4. asks the LLM to answer like a tutor who has read the material (the owner's policy since 2026-12-04, below). If Gemini is busy (error 503 or 500) before any text is shown, it is asked once more after `LLM_RETRY_SECONDS` (`LLM_RETRIES`); if it is still busy the student sees "The AI service is busy right now. Try again in a minute.";
5. checks the citations: citations to passages that were not given are removed;
6. lists the cited pages with links to the file in Drive. Pages read by text recognition, or with equations and diagrams, come with a note to check the page;
7. shows **suggested next questions** (owner's request, 2026-12-04, like the grey follow-up text in Claude): the answer's last block, "Follow-ups:", holds 2 or 3 short questions the student might ask next, written by the same Gemini call (no extra call). `split_follow_ups` takes them off the answer (the heading may also be worded "Follows:" or "Follow-up questions:", which Gemini sometimes writes), drops citation marks, links, tags, repeats, the question just asked and lines over `CHAT_FOLLOW_UP_CHARS`, and keeps `CHAT_FOLLOW_UPS` (3). They show as buttons under the last answer ("Ask next:"), and the first is the grey hint in the empty question box ("Try: …"). Clicking one asks it as if typed, so it counts against the daily cap like any question. If the model gives none, three standard ones are shown ("Explain it more simply", "Give me an example of that", "Explain it step by step"). None are shown after a refusal, an error, the page list without AI, or in hint mode (which has its own next-step button). **Tab** in the empty question box fills it with that grey suggestion (now in normal text, ready to send with Enter or to edit first); Tab after the student has typed something does nothing special. Streamlit's box has no such option, so a small fixed script of ours does it (`TAB_ACCEPTS` in `app/chat_page.py`, through `st.html(..., unsafe_allow_javascript=True)`): it reads the suggestion from the box's grey text when Tab is pressed, so no model text is ever placed inside the script, and sets it as the box's plain-text value.

**Conversation starters** (2026-12-06, owner's request: a new chat was "just a blank screen … they have no idea what to ask"). A new, empty chat (not an opened saved one) shows "What's your doubt?", a line on where answers come from, and four questions as cards, two per row, whose text wraps (`preppath/chat/starters.py`, `show_starters` in `app/chat_page.py`): "Which topics matter most for the exam?", then "Explain <topic> simply", "What came in past papers on <topic>?" and "Solve a numerical on <topic> step by step", on the course's three published topics with the highest past-paper weight (different topics; the part of a name before a colon, cut at `CHAT_STARTER_TOPIC_CHARS`). Without three published topics there are four general questions. A starter is asked like a typed question (hint mode included) and counts toward the daily cap; the starters go away once the chat has begun and come back with New chat. In the side panel, Ask is shown as **Ask a doubt** in bold with a yellow bulb and the line "Answers from your notes" under it; the other pages have a small icon each (`PAGE_LABELS`, `PAGE_CAPTIONS` in `app/study.py`).

**Saved chats** (2026-12-05, owner's request: "session history to be stored on relogins and maintained on the database", listed in the side panel like Claude's). After every answer the open chat is saved: in Supabase for a logged-in student (`conversations`, `supabase/migrations/0009_chat_history.sql`: own rows only, admins included), in `data/laptop_study.json` in laptop mode. `preppath/chat/history.py` turns the page's messages into JSON and back: questions, replies (kind, text, sources, suggestions, hint level) and, for the last answer only, its pages' text, which a follow-up question needs; a chat keeps its last `CHAT_SAVED_MESSAGES`. The side panel lists the last `CHAT_LIST_ROWS` chats under Privacy, newest first, as "course · first question"; clicking one opens it on Ask in its course, and a new question carries on from it. **New chat** starts an empty one; each chat's ⋮ menu has **Delete** (with a "cannot be undone" note). A chat that cannot be saved (database down, or 0009 not run yet) never stops the answer: the page says so and the error log gets `chat_save`. Logging out clears the list and the open chat from the browser session.

**What kind of reply** (`preppath/chat/prompt.py`, `preppath/chat/chat.py`, owner's decision of 2026-12-04: "it should first tell that it's not from the material but it should answer the question like an LLM would"):

| The material… | Reply |
|---|---|
| answers the question | An answer citing the pages, `[1]`, `[2]` |
| answers part of it | The cited answer, then a paragraph "Beyond your course material:" with no citations |
| does not answer it, but it is about the course's subject | A **general answer**: the label "Not from your course material: a general answer by the AI; check it against your notes or ask your instructor", the answer, and the closest pages of the material |
| is beside the point: the question is off-topic (programming, geography…) or asks for graded work to hand in | Declined, with no pages |

An answer the model wrote with no valid citation is shown as a general answer, never as one from the material. The reranker score is still worked out and kept (`Reply.support`), but it no longer stops the model: before 2026-12-04 a score below `REFUSAL_THRESHOLDS` refused at once, which refused course questions the material covers in other words (see the student-style conversations below).

**Course facts** (`preppath/chat/facts.py`): one extra passage, cited as "PrepPath course facts", built from the published topics and past-paper questions: each topic's unit, PYQ weight, number of past-paper questions and marks, the highest weights, and the topics asked most in midsem and endsem papers. So "which topic has the highest chance of coming in the exam?" gets an answer from the reviewed topic list. The deployed app reads them from Supabase, laptop mode from `data/topics/<course>_published.json`.

**Hint mode** (the toggle): the first reply is a hint; a button asks for the next step, then the full solution.

**Explaining the answer again** (2026-12-04): when the rewrite in step 1 finds that a follow-up only asks to have the previous answer explained again ("explain that more simply", "give me an example", "I don't understand, step by step"), the search is skipped. The LLM gets the previous answer and its pages, and may rephrase or simplify them, citing the same pages. A request for an example ("a numerical example of that", "solve one") also searches the course, and up to `CHAT_EXAMPLE_PASSAGES` new pages are added, so a solved example from a tutorial, assignment or past-paper solution can be used and cited; only if none fits does the model make one up, labelled "Example with made-up numbers". Either way the example is worked step by step to the final number with units (a rule for every answer since 2026-12-04, after an example stopped at the formula). The citation check still applies, and the reply carries the note "Explained again from the same pages as the answer above". A follow-up that asks anything new ("how is it reduced?") gets a new search plus the previous answer and its pages (step 3). Without the model's rewrite, a short message with words like "simpler", "example" or "don't understand" is treated the same way.

### Answers are off for now

`LLM_ALLOWED = True` in `preppath/config.py` since 2026-12-02, when the owner allowed Gemini (see [evidence.md](evidence.md)). Answers are written only when `GEMINI_API_KEY` is set; without it, or with `LLM_ALLOWED = False`, the app shows the pages that best match the question instead. Search and links work the same way.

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

Copy the tuned threshold for the setup you use into `REFUSAL_THRESHOLDS`. Since 2026-12-04 the app records the score against it but no longer refuses below it (see above); the measure stays as a check of the search.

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

### Student-style conversations (2026-12-04)

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_chat chats --course CE361 --label after
```

Plays the conversations in `data/eval/<course>_student_chats.json` (questions in students' own words, with follow-ups that depend on the answer before) through the chat as the Ask page does, with the course facts. Each turn says what it expects: `material` (an answer citing course pages), `facts` (an answer citing the course facts), `answer` (any useful answer, general ones included) or `refuse` (off-topic or graded work). The results are saved under the label (`data/eval/<course>_student_chats_<label>.json`), and the report `data/reports/<course>_student_chats.md` shows every saved run side by side. The code is `preppath/chat/student_eval.py`.

### Agentic Ask (Phase 10, on since 2026-12-05)

With `AGENT_ENABLED = True` in `config.py` (on since 2026-12-05, the owner's decision from the measures in [evaluation.md](evaluation.md) section 7), after the same first search Gemini may call three tools of ours before it answers (`preppath/chat/tools.py`): `search_course` (the page's course only; up to `AGENT_SEARCH_PASSAGES` new passages, numbered after the others and cited like them), `calculate` (our restricted calculator, never run as code) and `past_papers` (a published topic's past-exam questions, as one passage). Our code runs the loop (`Chat._with_tools`): at most `AGENT_MAX_STEPS` tool turns, `AGENT_CALLS_PER_TURN` calls run per turn, and a last turn with no tools and a note to answer now. Each tool used adds a step (`Reply.steps`), such as "Calculated: 1 - (1 - 1/25)^10 = 0.335167", shown as a grey "Steps: …" line under the answer and saved with the chat; that line is the only record of tool use, so the prompt tells Gemini never to write that it used a tool, and `without_tool_talk` in `chat.py` takes phrases such as "Using the calculate tool:" out of the answer (as it streams and when it is finished) whether a tool was used or not ("Using a calculator, …" stays: the word "tool" must be there); while the tools run the page shows "Working it out: searching, calculating or looking up past papers…". The published topics and past papers are read for `past_papers` only when the agent is on. Every turn counts as a model call (Admin → Monitoring). Set to `False`, Ask is exactly as described above, with one Gemini call per answer (plus the rewrite for a follow-up); that is the switch to use if the free daily limit runs short. Measured (section 7 of evaluation.md): the same numericals right as without it, the student-style tests unchanged, about 1.9 Gemini calls per answer instead of 1. To measure with or without it whatever the switch says: `scripts.evaluate_chat numericals` or `chats` with `--agent` (on) or without (off).

### Numericals check (Phase 10, 2026-12-05)

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_chat numericals --course CE361 --label before
```

Asks Ask every approved generated numerical practice question (`data/practice/<course>_published.json`; their answers were recomputed by our calculator when they were made), each as a student's first question, and compares the answer's numbers with the expected one within `NUMERIC_TOLERANCE` (2%). **Right**: some number in the answer matches; **final right**: the answer's last number does (both before any "Beyond your course material" paragraph; citation marks are not numbers, and 33.5% also counts as 0.335). Each answer also records the Gemini calls it took and its seconds. It is saved the moment it arrives (`data/eval/<course>_numericals_<label>.json`), with `EVAL_PAUSE_SECONDS` between questions. If Gemini's free limit is hit, the question is asked again after each wait in `EVAL_LIMIT_WAITS` (a per-minute limit passes); if it is still refused the run stops, and the same command later goes on with the questions not yet answered (error replies are asked again). The report `data/reports/<course>_numericals.md` puts every saved run (before, after) side by side and lists the answers without the right number. The code is `preppath/chat/numericals.py`.

## Limitations

- The key-point measure matches words, not meaning: an answer that says the same thing in other words scores lower. The blind grades are the real check.
- Equations in typed PDFs are not read as text (see [indexing.md](indexing.md)), so answers about a formula may cite the right page without quoting it.
- Without the LLM there is no rewriting by the model: a short follow-up is joined to the previous question by a simple rule.
- A general answer is the model's own knowledge: it is labelled, but nothing checks that it is right.
