# Plan and checked facts

The full specification is in [PROJECT.md](PROJECT.md). This file tracks progress and what was checked.

## Phases

| Phase | Goal | Status |
|---|---|---|
| 0 | Setup | Done, approved on 2026-12-01 |
| 1 | Drive ingestion for CE 361 | Done, approved on 2026-12-02. Permission request not yet sent |
| 2 | Parsing and indexing | Done, approved on 2026-12-02. Model comparison on real questions pending |
| 3 | Cited doubt chat and evaluation | Done, approved on 2026-12-02. Gemini answers on since 2026-12-02; faithfulness 12 of 12 |
| 4 | Login and first deployment | Done, approved on 2026-12-03. Two-account check passed 2026-12-04; 5-student test and demo video still open |
| 5 | Topics and PYQs | Done (approved 2026-12-03) |
| 6 | Lessons | Done (approved 2026-12-03) |
| 7 | Diagnosis, practice and planner | Done, approved on 2026-12-03. Short tasks moved whole to the next day: later |
| 8 | Mock paper | Done, approved on 2026-12-03. Two-account check (with mock attempts) passed 2026-12-04 |
| 9 | Complete and ship | Plan approved 2026-12-03; 9a (admin page) done and checked on the deployed app; 9b (one ingestion command) done, real dry run on CE 361; 9c (end-to-end test and CI) built, first GitHub run failed on a Windows-only call (fixed); 9d (monitoring and backup) done: monitoring checked on the deployed app, a real backup restored into an empty copy with every table's rows matching; 9e (CE 351) done and checked on the deployed app; 9f (evaluation) done, report in evaluation.md, approved by the owner on 2026-12-04; Ask overhaul (2026-12-04, owner's request) and its follow-up fixes deployed and approved by the owner on 2026-12-04; 9g: two-account check passed; closed by the owner on 2026-12-05 after two friends used the app and found it useful (informal, no quiz; kit in student_test.md); 9h documents drafted 2026-12-04 (add_course.md, architecture.md, limitations.md, demo.md), demo video by the owner |
| 10 | Agentic Ask | **Done 2026-12-05: on for the deployed app** (owner's 10g decision, "Turn it on"). Plan approved 2026-12-05; 10a done (tool calling works with real calls; thought signatures must be sent back unchanged); 10b done (agent off: numericals 40 of 40 CE 361, 48 of 49 CE 351, the miss a wrong published answer; 1 call, 5–6 s per answer); 10c done (the three tools and our runners, `preppath/chat/tools.py`); 10d done (the loop in `chat.py` and `llm.py`, behind `AGENT_ENABLED = False`; three real questions answered with tools); 10e done (the steps line and saved steps, checked on the laptop page); 10f measured (numericals tie at 88 of 89 against the corrected answers, chats unchanged, about 1.9 calls per answer), the owner graded 6 tool answers, 6 of 6 faithful; after the first deployed use, answers no longer mention the tools (prompt rule and filter, 2026-12-05) |

## Phase 10 plan: agentic Ask (approved 2026-12-05)

Owner's request (2026-12-05): "what should we add to make our project agentic rag enabled", then "Write the plan" after the suggestion below. Approved by the owner on 2026-12-05 ("approve the plan, start with 10a"). This goes beyond the spec, so it is a phase of its own.

**What changes.** Ask today is a fixed pipeline: our code runs rewrite, search, answer and check in the same order every time. In agentic Ask, Gemini may also call tools and decide again after seeing each result, within a cap, before it answers. Our code still owns everything around it: which tools exist, their limits, the course, the citation check and the reply kinds.

**Why, honestly.** The current pipeline already does well on our tests (recall@5 100% and 93%, every student-style turn as expected), so the gain is at the edges: numbers worked out exactly instead of by the model, a second search when the first finds the wrong pages, and past-paper questions on request. Each is measured before and after (step 10f), and the agent stays off on the deployed app unless the numbers support it.

**Design**

1. **Search first, as now.** The rewrite and the first search (8 passages, course facts, the previous answer and its pages) stay the same. Gemini then gets the passages and three tools. A question it can answer at once costs the same Gemini calls as today (rewrite + answer).
2. **The loop (our own code, no LangChain).** Each turn, Gemini either answers (streamed to the page, as now) or calls tools. Our code runs each call, adds the result, and asks again. At most `AGENT_MAX_STEPS` (3) tool turns; after that the tools are switched off for the last turn, so it must answer. Gemini's own automatic function running is switched off: only our code runs tools.
3. **Three tools.**
   - `search_course(query)`: the same hybrid search and reranker, only in the course chosen on the page (Gemini cannot choose the course), up to `AGENT_SEARCH_PASSAGES` (4) new passages, numbered after the ones already given so they can be cited like any passage. The query is cut to `AGENT_QUERY_CHARS`.
   - `calculate(expression)`: our restricted calculator (`preppath/practice/calc.py`: parsed, never run as code). Returns the number, or the calculator's error so Gemini can correct the expression.
   - `past_papers(topic)`: the course's published past-paper questions on a topic from the published topic list (year, exam, marks, question text), given as one numbered passage ("PrepPath past papers"), like the course facts.
4. **What the student sees.** A small line under the answer when tools were used, e.g. "Searched again: active passive earth pressure · Calculated: 1 − (1 − 1/25)^10 = 0.335 · Past papers: Return period". Saved with the chat (no migration needed: chats are JSON). Every mode gets the tools (answer, explain again, hint steps); the hint ladder's own buttons are unchanged.
5. **Safety.** Tool inputs from Gemini are data: length caps, the course fixed by the page, topics matched against the published list, expressions only through the calculator. Tool results are quoted like passages, so text inside them cannot pose as instructions. A passage that tries to make Gemini call tools can at most cause a few more searches, within the cap. Nothing Gemini writes is run as code.
6. **Switch and limits.** `AGENT_ENABLED` in `config.py` turns the loop on or off; off is exactly today's Ask. Worst case per answer: rewrite + 4 Gemini turns, against today's 2 calls; the monitoring page already counts model calls per answer.

**Steps**

1. **10a. Check the API.** The current function-calling page documents Google's newer Interactions API, not the `generate_content` calls PrepPath uses (checked below). One small real call on the laptop with `gemini-3.5-flash-lite`: declare a tool, switch off automatic calling, get a function call, send the result back with the model's turn unchanged (thought signatures), and get the final answer, streamed. Findings recorded under "Checked on 2026-12-05". If it does not work reliably, stop and report before building.
2. **10b. Baseline (before).** A numericals check: the approved generated numerical questions with checked answers (about 40 for CE 361, 49 for CE 351) asked through Ask; a reply counts as right if its final number matches the answer within `NUMERIC_TOLERANCE`. Run with `AGENT_ENABLED = False`, plus calls and time per answer. Free-tier limits: run in batches over two days if needed. **Done 2026-12-05** (`scripts.evaluate_chat numericals`, `preppath/chat/numericals.py`): CE 361 40 of 40, CE 351 48 of 49 (the miss is a wrong published answer: Ask was right), 1.0 Gemini call and 5.1 s / 6.3 s per answer. The set has no room to show a gain: details in `docs/evaluation.md` section 6.
3. **10c. Tools.** `preppath/chat/tools.py`: the declarations and our runners, with tests (caps, the course fixed, bad expressions, unknown topics, quoting). **Done 2026-12-05** (owner: "build c", after choosing not to build a harder numericals set first): `Tools.run(name, args, first_number)` never raises for Gemini's input, gives new passages numbered after the given ones, skips passages already given, and returns a short step for the line under the answer; the declarations are plain JSON schema (`past_papers` lists the published topic names, and is left out without topics), turned into Gemini's types in 10d. Limits in `config.py` (`AGENT_SEARCH_PASSAGES`, `AGENT_QUERY_CHARS`, `AGENT_PAST_PAPERS`, `AGENT_PAST_PAPER_CHARS`, `AGENT_STEP_CHARS`). 13 tests. Not yet called by Ask: that is 10d.
   **10d done 2026-12-05** (owner: "Start 10d"): `Chat._with_tools` runs the loop (at most `AGENT_MAX_STEPS` tool turns, `AGENT_CALLS_PER_TURN` calls run per turn, every call answered; tools never run on the last turn); `GeminiLLM.agent` gives a session whose `stream(final)` and `respond(results)` keep the model's turn unchanged; one `CountedLLM` (`llm.py`) counts every turn for monitoring and the numericals check. A last turn with no text at all is an error ("try asking again"), not a refusal. `AGENT_ENABLED = False`, so Ask is unchanged until 10g. 16 tests with a scripted model (`FakeAgentLLM`) and a stand-in Gemini client; suite 821. Real calls: see Checked on 2026-12-05.
4. **10d. The loop.** In `preppath/chat/llm.py` (Gemini with tools, retries as now) and `preppath/chat/chat.py` (the loop, the cap, numbering new passages, the citation check over all passages). The test model (`FakeLLM`) learns to script tool calls; tests for every branch: no tool, each tool, the cap, a failing tool, a Gemini error mid-loop, and `AGENT_ENABLED = False` giving today's behaviour.
5. **10e. The page.** The steps line, saving steps with the chat, the monitoring counts; app tests. **Done 2026-12-05** (owner: "Start 10e"): a grey "Steps: …" line under an answer that used tools (`steps_line` in `app/chat_page.py`), a "Working it out…" note while the tools run, the steps saved with the chat (no migration: chats are JSON), and the published topics and past papers given to Ask for `past_papers` (`course_rows`, read only when the agent is on). Monitoring needed no change: every agent turn already counts as a model call. Also fixed: a saved chat's course-facts or past-papers source now reopens with its own name and no Drive link (`history.py`). 4 new tests; suite 825. Checked on the laptop page with Gemini, the switch on for the check only: a CE 351 footing question answered 2200 kN with "Steps: Calculated: 550 * 2 * 2 = 2200", kept after a reload; the test chat deleted and the switch set back to off.
6. **10f. Measure (after).** Measured 2026-12-05 (owner: "Start 10f"), results in `docs/evaluation.md` section 7; `scripts.evaluate_chat run` was not repeated: it measures the search, which the agent does not change (the first search is the same), and its refusal accuracy is for the old refusal policy. Owner's grades of 6 tool answers: 6 of 6 faithful ("all yes", 2026-12-05). 10f done. The numericals check, `scripts.evaluate_chat run` and `chats` on both courses with the agent on; calls and time per answer; the owner grades 6 answers that used tools (faithful or not). Results in `docs/evaluation.md`, before and after side by side.
7. **10g. Decide and document.** **Done 2026-12-05:** the owner turned it on ("Turn it on"): the three rules hold on the corrected answers (numericals 88 of 89 both ways, student-style tests unchanged, about 1.9 calls per answer), with the cost (twice the calls on the shared free limit) written in `docs/limitations.md`. `AGENT_ENABLED = True`; docs updated (chat.md, architecture.md, limitations.md, demo.md scenes 6 and 7, README.md, evidence.md, CLAUDE.md). The owner pushes and reboots; no database change. The agent stays on for the deployed app only if: numericals right ≥ before, no drop on the student-style tests, and on average no more than 3 Gemini calls per answer. Docs: chat.md, architecture.md (diagram), limitations.md, evidence.md, demo.md (a scene showing a tool step), CLAUDE.md. The owner pushes; no database change.

**Done when** agentic Ask is built and tested, the before/after numbers are in `docs/evaluation.md`, and the owner has decided on/off for the deployed app from them.

**Not in this phase:** a self-check pass on every answer (one more call each), study-coach tools (planner, mastery, quizzes), splitting questions into parts (the search tool covers most of it).

## Phase 9 plan (approved 2026-12-03)

Owner's choices (2026-12-03): the admin page lives in both places (an admin-only page on the deployed app, and one combined admin app on the laptop); the owner gives the second course (code, name, Drive link); the admin page is built first. Open items that can wait stay for later; the ones Phase 9 needs are in its steps.

Goal (from the spec): a new user can complete the whole flow on the live app, and the owner can add a course by following the README.

1. **9a. Admin page.** Migration 0007: an `admins` table (user ids, written only from the Supabase dashboard or the laptop's secret key) and an `is_admin()` check used by row-level security, so only admins can read all reports and errors; checked on the server, not just hidden in the page. Deployed app: an **Admin** page shown only to admins: reported answers (mark handled, with a note), the review status of topics, lessons, questions and mock papers, and the monitoring view (9d). Laptop: one admin app that brings the existing review pages together (documents and labels, topics and PYQ tags, lessons, practice questions and hints, mock papers, chunks).
2. **9b. One ingestion command.** `scripts.pipeline run --course X`: crawl → classify → stop until the owner has reviewed and approved the files → parse → chunk → index → upload approved files to Qdrant Cloud. Each step records what it finished, so a rerun resumes after a failure; a closing report lists the errors by file and step.
3. **9c. End-to-end test and CI.** An automated test of the whole student flow in laptop mode with fakes (sign-up, diagnostic, plan, lesson, Ask, practice, mastery update, revised plan, mock paper, results), and a GitHub Actions workflow running all tests with no real secrets (free tier; the owner pushes it).
4. **9d. Monitoring and backup.** Response time and model calls per day recorded with the existing usage and error rows, shown on the admin page. A backup script that saves the database to a local file and a restore script, tested on a copy, never on the live project without the owner's yes. Kept out of Git (student data).
5. **9e. Second course.** The owner gives the course; its link goes only in `data/courses.local.json`. The one command runs it, the owner reviews its files on the laptop admin app, and its topics, lessons and questions follow the same commands as CE 361, with no code changes. Any change found needed is a bug to fix and is reported.
6. **9f. Evaluation.** The owner checks the draft question files; the chat evaluation runs again; the same questions go to plain Gemini (no course passages) for comparison of correctness, citations and refusals; results go in an evaluation report with real numbers. Detailed plan approved by the owner on 2026-12-04 ("Approve, with CE 351"): a laptop page for checking the question files (correct, fix or drop each question, add questions in the owner's own words, saved at once); the chat evaluation again; plain Gemini without passages on the same answer-set questions (refusals, citations, key points covered, and the owner's blind grades of about 10 answer pairs); a smaller CE 351 set (20 retrieval, 10 answerable, 10 unanswerable) drafted by Claude and checked by the owner; the report in docs/evaluation.md.
7. **9g. Students.** Key rotation and the two-account check first. Then 5–10 students use the live app with a short quiz before and after; the owner records where they struggle; the main problems are fixed; the quiz comparison is reported as early evidence only. The kit (session script, two quiz forms from the approved practice questions, feedback questions, results sheet) is `docs/student_test.md`. Owner's decisions (2026-12-04): the keys are not rotated; one friend will test the app later, instead of 5–10 students; the spec's 5-student test is therefore not met, and the results will be reported as one person's use.
8. **9h. Delivery.** A setup guide (adding a course by following the README), an architecture diagram, the evaluation report, known limitations, a demo script, and the owner's updated demo video.

Done when: a new user completes the whole flow on the live app, a second course was added by following the README with no code changes, CI passes on GitHub, and the documents above are delivered.

## Phase 8 plan (approved 2026-12-03)

Owner's choices (2026-12-03): the mock endsem is one paper with two sections, Part I (20 marks, 60 min) then Part II (70 marks, 120 min); TRUE/FALSE in Part I has negative marking, as in the paper; first 1 mock midsem and 1 mock endsem.

Goal: on the deployed app, a student takes a timed mock midsem or endsem that follows the real papers' marks, question types and time, gets it marked, sees results per topic with solutions and citations, and mastery and the plan update.

What the reviewed past papers show (headers read from the parsed first pages):

| Paper | Marks | Time | Questions | Topics |
|---|---|---|---|---|
| Midsem 2025 | 45 | 120 min | 8 objective ("tick the correct option(s)", can be more than one), 8 numerical parts, 1 theory | 8 early topics (unit hydrograph 15, precipitation data 12, S-curve 10 …) |
| Endsem 2025, Part I | 20 | 60 min | 11 TRUE/FALSE (negative marking), 4 short numericals | later topics |
| Endsem 2023, Part II | 70 (file holds 20) | 120 min | long numericals (10 marks, several parts) | routing, aquifers |
| Quiz II 2025 | 10 | 40 min | 4 numericals | later topics |

So each exam rests on 1 or 2 papers, and the endsem is pieced together from parts of two years: the app must warn about this.

1. **Blueprint per exam (our code).** Total marks and time from the paper headers; sections by question type with their marks share and typical marks per question; topic marks within the exam's scope = observed share blended toward equal (as the PYQ weights), so a topic in scope with no past marks still gets a little. Scope: midsem = the topics its paper covers and those before them in study order, endsem = the rest (draft from the papers, the owner confirms on the review page). Too few papers (under `MOCK_MIN_PAPERS`, 3): a warning on the paper and in the results.
2. **Mock questions (laptop, Gemini, once).** For each blueprint slot, a new question from the topic's citable passages (as the lessons and practice questions): objective (one or more correct options, or TRUE/FALSE), numerical with parts (each part: expression, answer, unit, marks) or short theory (model answer and marking points). Each cites its pages and has a hint and full solution. Not the past-paper questions themselves (students already see those in Practice).
3. **Verified answerable and solvable (our checks plus an independent solve).** Our code: valid citations, numbers in the cited passages, the calculator recomputes every numerical part, marks add up to the slot. Then a second Gemini call solves the question from the passages without seeing the answer; our code compares (options, or numbers within `NUMERIC_TOLERANCE`). A disagreement or a failed check becomes a note for review. Generated text is never run as code.
4. **Owner review page** (`scripts/mock_app.py`): the whole paper with its blueprint, each question with answer, our calculator's result, the independent solver's answer and the notes; approve, reject or redo per question; a paper is published only when all its questions are approved.
5. **Mock paper screen** (inside Practice, as the spec says): choose a published paper, see marks, time and the few-papers warning, start. Timer from a start time saved in the database (a refresh or a lost connection does not reset it); answers saved as the student goes; at time end the paper is marked with what was saved.
6. **Marking (our code).** Objective as the paper does it (all correct options needed; TRUE/FALSE with the paper's negative marking, if the owner wants it); numerical parts within tolerance, marks per part; theory self-marked against the model answer and labelled as such.
7. **Results.** Total and per section, marks per topic against the topic's share, every question's solution with citations, time used. Each topic's mock score updates mastery once (new = 0.7 × old + 0.3 × score), so readiness and the plan change; Today's plan offers the weakest topics first.
8. **Database (migration 0006).** `mock_papers` and their questions, read-only for students; `mock_attempts` (start time, answers, marks), each student only their own rows, granted only to signed-in students.
9. Tests for every module (blueprint from the papers, the checks, marking with negative marks and parts, timer edges, results and the mastery update), the check and solver agreement rates, the owner's review, one mock on the deployed app, docs.

About 2 Gemini calls per question (write, then solve): a midsem of about 15 questions is about 30 calls. No AI while students use it.

Done when: on the live app a student can take a timed mock midsem and endsem built on the real papers' pattern, with the few-papers warning, get it marked, see results per topic, and see mastery and the plan update; students see only owner-approved papers.

## Phase 7 plan (approved 2026-12-03)

Goal: on the deployed app, a student picks a course, sets the exam date and daily hours, takes a 10-minute diagnostic, gets a day-by-day plan, practises with hints, and sees mastery and the plan update after each practice.

What the data allows: the 39 reviewed past-paper questions are uneven: 4 topics have none (Transpiration, Infiltration indices, Synthetic hydrograph, Steady flow to a well) and 6 have one. A diagnostic and practice for every topic need new questions made from the course pages.

1. Generated practice questions (laptop, Gemini): about 4 per topic from the topic's citable passages, like the lessons: 2 quick multiple-choice questions (diagnostic and quick checks) and 2 practice questions (numerical where the topic has numericals), each with a hint, a next step and a full solution, citing its pages, labelled generated.
2. Our checks: valid citations; numbers found in the cited pages; exactly one correct option; for numericals the model gives the calculation as an expression and our own restricted calculator (arithmetic and math functions only, never generated code) computes the answer and compares. Failures become notes.
3. Hints for past-paper questions with a solution: a hint and a next step, so the hint ladder works for them too.
4. Owner review page: approve, reject or redo. Students see approved questions only.
5. Diagnostic (10 minutes): one quick multiple-choice question per topic (21, about 30 seconds each), with "not studied yet" counting as 0. Starting mastery = that score (0 or 1).
6. Mastery: new = 0.7 x old + 0.3 x score after each practice. Multiple choice and numericals marked by code (numericals within a tolerance in config.py); past-paper theory and derivation questions self-marked after the solution (got it / partly / not), labelled as such. Prerequisite trace: on failure, test parent topics until the earliest weak one, which the plan moves up.
7. Planner (our own code): priority = blended PYQ weight x (1 - mastery); prerequisites first; minimum and maximum time per topic in config.py; never more than the daily hours until the exam; if time is short, say which topics are dropped (never keep a topic while dropping its prerequisite). Daily tasks: learn a lesson, practise a topic. Recalculated after each practice.
8. Screens (the spec's four): Today's plan (setup, diagnostic, today's tasks, progress, readiness = PYQ-weighted mean mastery), Learn (the Topics page), Practice (questions, hint ladder, marking), Ask (the doubt chat).
9. Database (migration 0004): per-student settings, mastery, attempts and finished tasks, each student reading and writing only their own rows; new question columns (options, answer, hint, next step, review status), read-only for students. The two-account check runs before students are invited.
10. Tests for every module (planner edge cases: too little time, zero hours, a past exam date), the question-check pass rate and the owner's review, one full student flow on the deployed app with a test account, docs.

No AI calls while students use it: marking, mastery and planning are our own code; questions and hints are made once on the laptop (about 25 to 30 Gemini calls).

Done when: on the live app a student can set the exam date and hours, take the diagnostic, get a plan that respects prerequisites and hours, practise with hints, and see mastery, the plan and readiness update; students see only owner-approved questions.

## Phase 6 plan (approved 2026-12-03; phase approved 2026-12-03)

Goal: every CE 361 topic has a stored lesson made only from the course material, every claim citing a page, readable by students only after the owner approves it.

What the data allows: 20 topics have enough slide and note chunks; Transpiration has 1 chunk, so its lesson is short and names what the material does not cover. Some equations are images on the slides, so lessons point to the slide page for them.

1. Passages per topic: the topic's tagged chunks that the deployed chat can cite (Qdrant Cloud), numbered; current (2025) slides first, then older notes, then tutorials and solutions; each with file, page and year.
2. Generate (Gemini, laptop only), one JSON reply per lesson: why it matters, prerequisites (from the graph), first-principles explanation, formulas with symbols, units and assumptions, a solved example (from the course's own solutions or tutorials where one exists, else "not in the material"), and a quick check (2 or 3 questions with answers). Same rules as the chat: only the passages, cite [n], plain-text formulas, name what is not covered; where sources disagree, show both and say which is the current slide.
3. Versions: the detailed version first (owner's choice, 2026-12-03); shorter and simpler versions once the owner is happy with the detailed ones.
4. Our own checks: every sentence has a valid citation, citation numbers exist, every number in a formula or example appears in its cited passages, and no section is empty without a "not in the material" note. Failures become notes for the owner; the pass rate is reported.
5. Practice: the topic's reviewed past-paper questions (Phase 5). New practice questions come in Phase 7.
6. Review page (laptop, `scripts/lessons_app.py`): one lesson at a time with each citation's passage beside it; approve, reject, or redo with a note. Nothing reaches students unapproved.
7. Storage: a Supabase `lessons` table (topic, version, content, citations, model, date, review status), read-only for students, written by `scripts.lessons publish` with the laptop's secret key.
8. App: a Lesson section under each topic on the Topics page (version choice once there are several); citations link to the Drive page.
9. Evaluation and docs: the check pass rate, the owner's faithfulness grade on 5 lessons, tests for every module, docs updated.

Done when: every topic has a lesson the owner approved (or rejected with a reason), every claim cites a page, and students can read approved lessons in the app.

Status (2026-12-03): steps 1 to 8 done. 20 detailed lessons approved by the owner and published to Supabase (Transpiration rejected: too little material); the Topics page shows them (laptop preview, and the deployed app after a reboot). Our checks: 16 of 21 lessons pass every check (3 with an uncited "why it matters" point, 1 naming Thiessen, which no passage mentions, and Transpiration with no lesson; details and the fixed copied-note mistake in [evidence.md](evidence.md)). Step 9 done: tests and docs, and the owner graded 5 of 5 sampled lessons faithful (2026-12-03). Phase 6 approved by the owner on 2026-12-03. Usage in [lessons.md](lessons.md).

## Phase 5 plan (approved 2026-12-03)

Goal: every CE 361 topic has a reviewed place in a prerequisite graph, every typed past-paper question is split out and tagged, and each topic shows its share of exam marks and how well the material covers it. This feeds lessons (Phase 6) and the planner (Phase 7).

What the data allows: the 2025 course handout lists 5 units with about 25 subtopics and lecture counts. There are 9 exam files from 2023 to 2025; about 5 are typed with marks written in (endsem 2023 part II, endsem 2025 part I, midsem 2025, both 2025 quizzes). The 2024 midsem, endsem and quizzes are handwritten scans with too little readable text, so they are listed but not split.

1. Topic draft (laptop): Gemini drafts topics from the handout syllabus and the lecture headings, each with a one-line description, its prerequisites and the lectures that teach it. Our own code checks it: known IDs only, no self-links, and a cycle check that names the loop and rejects it.
2. Owner review page (laptop, `scripts/topics_app.py`): rename, merge or split topics, edit prerequisites, mark reviewed. Saving refuses a cycle. Nothing reaches the app until reviewed.
3. Chunk tagging: each chunk gets topic IDs from our own scoring (the reranker's score of the chunk against each topic, plus the lecture-to-topic map), written to the chunk payloads in the local and cloud index. The owner spot-checks a sample; accuracy is reported.
4. Past-paper splitting: our own rules split the typed papers at question numbers and read marks; Gemini only where the rules are unsure. Each question is tagged with topics, marks, type (numerical, derivation, theory, short), exam and year, with its file and page. The owner corrects tags on the review page.
   Changed while building (2026-12-03): the four typed papers have very different layouts (a true/false table, multiple-choice parts with options on separate lines, numericals with worked solutions mixed in), so rules would need a case per paper. Gemini splits each paper instead (4 calls) and our own code checks every question: its words must be in the paper, its topics reviewed, its page real, and the marks must add up to the paper's total. Failed checks become notes. The owner corrects the questions file in Excel, not on a page; the type "short" became "objective".
5. PYQ weight: a topic's share of marks across papers, shown with the number of papers and marks behind it. With few papers (about 5 here) the weight is blended toward equal weights, with the blend strength in `config.py`, and the raw counts are shown.
6. Coverage: each topic is marked covered, partial or missing from its tagged chunks and their support scores (for example, the W index is only named in the syllabus).
7. Storage: Supabase tables for topics, prerequisites and questions (the data model in PROJECT.md), readable by logged-in students and written only from the laptop with the Supabase secret key (in `.env` only, never in the Streamlit secrets). Topic IDs also go into the chunk payloads.
   Changed while building (2026-12-03): prerequisites are a list column on `topics` (as in PROJECT.md's data model), not a table of their own; the laptop checks them before writing.
8. App: a read-only topic view for students (topics by unit, coverage, PYQ weight with paper counts), so the deployed app shows the new data. No planner yet.
9. Tests for every module, evaluation figures in `evidence.md`, and the docs updated.

Status (2026-12-03): step 1 done and step 2 built (447 tests pass): Gemini drafted 21 topics in 5 units with no loops ([topics.md](topics.md)); the owner accepted all 21 as drafted on 2026-12-03. Step 3 built: 591 of 795 chunks tagged (both indexes); the owner accepted the tags on a 40-chunk spot-check (about 31 of 40 right on the assistant's reading). Step 4 done: 39 questions from the 4 typed papers, all accepted by the owner and published (figures in [evidence.md](evidence.md)). Step 5 built: `scripts.topics weights` (draft until the questions are reviewed). Step 6 built: `scripts.topics coverage` (20 covered, 1 partial, 0 missing). Step 7 done: `supabase/migrations/0002_phase5.sql` run by the owner; `scripts.topics publish --write` wrote the 21 topics (0 questions: none reviewed yet). Step 8 built: a **Topics** page beside the chat (`app/topics_page.py`), read-only, checked in the laptop preview; working on the deployed app with the owner's login (2026-12-03). Step 9: evidence and docs updated (481 tests pass); understanding questions asked 2026-12-03. Phase 5 approved by the owner on 2026-12-03.

Done when: the owner has reviewed the topic graph and it has no cycles; the typed papers are split and tagged, with the owner's corrections; each topic shows its PYQ weight with paper counts and a coverage status; and every question and tag traces to a file and page.

## Phase 4 plan (approved 2026-12-02)

Goal: IIT Kanpur students log in with their IITK username and a separate PrepPath password and use the cited chat on the deployed app, each seeing only their own data.

1. Check current documentation: Supabase Auth (email codes, passwords, rate limits, hooks or triggers that can reject non-IITK addresses, row-level security), the supabase Python client, Streamlit Community Cloud (memory, Python 3.13, secrets), the Qdrant Cloud free tier, and free SMTP providers (whether any needs a paid domain).
2. Login behind a small interface (`preppath/auth/`): sign up with an IITK username, mapped to username@iitk.ac.in; a code sent to that address; then a PrepPath password. Log in, log out, session expiry, password reset by email, limits on repeated attempts. The sign-up screen tells students not to reuse their IITK password. We never store or log passwords.
3. @iitk.ac.in only, enforced in Supabase itself (on the server), not just in the app.
4. Database (SQL files in the repo): students, usage, reports and errors, with row-level security so each student reads only their own rows.
5. Daily message cap counted on the server; caching of models and repeated searches; error logging without passwords or keys; a report button on every reply; a privacy notice saying what is stored and what is sent to the AI provider.
6. Cloud index: a laptop command copies approved chunks from the local index to Qdrant Cloud. Books and student submissions stay out; the handwritten notes stay out until their writers agree. Runs only after the owner confirms the instructors' permission.
7. Custom SMTP so codes reach students outside the Supabase team: compare free providers, then the owner sets one up in Supabase.
8. Deployment: stop and give the owner the commands; the owner pushes to GitHub and deploys on Streamlit Community Cloud with the secrets; check memory there.
9. Test: two test users, one outside the Supabase team, log in and cannot read each other's data; API limit errors are shown clearly. Then the owner tests the chat with 5 students, records where they struggle, and records a backup demo video.

Tests use a fake login and database; the real Supabase project is checked with a script and the two test users.

Done when: two test users, including one outside the Supabase project team, can log in on the deployed app, cannot read each other's data, and the app handles API limit errors clearly.

Status (2026-12-02): steps 1 to 6 built and tested with stand-ins (418 tests pass). On the real Supabase project: the SQL, the sign-up hook, the email settings and templates, Gmail SMTP and the owner's own sign-up and login work (results in [evidence.md](evidence.md)). Since then: the Qdrant Cloud upload (690 chunks), the Gemini key, and the deployment at `preppath-iitk.streamlit.app`, where the owner's login and a cited answer work. Not yet run: the two-user check and the 5-student test ([deploy.md](deploy.md)). The decisions found while checking the docs are below.

- [x] Login (code by email, then a PrepPath password), log out, expiry, per-username attempt limits
- [x] SQL: tables, row-level security, daily cap function, IITK-only sign-up hook
- [x] Daily cap, search cache, error log, report button, privacy notice
- [x] Cloud upload command (dry run by default) and the two-user protection check
- [x] Email provider comparison: a dedicated Gmail account with an app password (no domain needed)
- [x] Owner: Supabase project, SQL, hook, templates, SMTP ([deploy.md](deploy.md) steps 1 to 3); first real login worked on 2026-12-02
- [x] Owner: decided to upload without waiting for written permission (2026-12-02)
- [x] Owner: Qdrant Cloud account, then the cloud upload (step 4): 690 chunks from 47 files on 2026-12-02; handwritten files kept out for now
- [ ] Owner: two test accounts and `scripts.check_supabase` all PASS (step 5)
- [x] Owner: push to a private GitHub repository and deploy on Streamlit Community Cloud (step 6); owner's login and a cited answer work on the deployed app (2026-12-03)
- [ ] Owner: 5-student test; demo video
- [x] Owner approves Phase 4 (2026-12-03, with the two-account check, the 5-student test and the demo video still open; the two-account check comes before any students are invited)

Needs from the owner: free accounts for Supabase, Qdrant Cloud and Streamlit Community Cloud, and an SMTP provider; keys in `.env` and in the Streamlit secrets; confirmation of the instructors' permission before the cloud upload; the Gemini decision (without it, the deployed chat shows matching pages); pushing to GitHub; the 5-student test.

## Phase 3 plan (approved 2026-12-02; phase approved 2026-12-02)

Goal: a student asks a CE 361 doubt in the app and gets a streamed answer that cites file and page, or a clear refusal when the course material does not support one.

1. Check current documentation: Gemini API (SDK, model name, free-tier limits, whether free-tier inputs are used by Google), the FastEmbed cross-encoder reranker, Qdrant's query API.
2. Test questions first, before any tuning: draft 25 answerable questions (with the pages and key points of a good answer) and 25 unanswerable ones (checked to be absent from the material). The owner checks them. All 100 questions are split at random into a tuning half and a reporting half.
3. Search (own code): dense + BM25, our own fusion, then the cross-encoder reranker. Only the student's course is searched.
4. Refusal (own code): if the best reranked passage scores below a threshold, say the material does not cover it and show the nearest pages. The threshold is tuned on the tuning half only.
5. Answers: the LLM sits behind a small interface (a fake one for tests). Passages go into the prompt as quoted data, never as instructions. The answer cites passages as [1], [2]; our own checker keeps only citations to passages actually given, and an answer with no valid citation becomes a refusal.
6. Follow-up questions are rewritten into standalone ones using the last few messages. If rewriting fails, the question is searched as typed.
7. Hint mode: hint, then next step, then full solution, one at a time.
8. Citations link to the original page. For equations and diagrams, and pages flagged `ocr` or `garbled`, the answer says to check the page.
9. The chat becomes the app's first real screen (`streamlit_app.py`), running on the local index.
10. Evaluation: dense vs hybrid vs hybrid + reranker. Recall@5 on the retrieval questions, refusal accuracy on answerable and unanswerable questions, and faithfulness (every claim supported by a cited page), judged by the owner on a sample of the reporting half. Reported on the reporting half only.

No code is run from LLM output. Login, daily caps and deployment are Phase 4.

Done when: the chat answers CE 361 questions with page citations on this laptop, refuses unanswerable ones, and the evaluation report compares the three search setups on the reporting half.

Status (2026-12-02): steps 1 to 10 built and tested (378 tests pass). Evaluated on the real CE 361 index with the draft questions: recall@5 100% with hybrid search, refusal accuracy 96% with the reranker (figures in [evidence.md](evidence.md)). LLM answers are off (`LLM_ALLOWED = False`) until the owner's Gemini decision, so the chat shows matching pages and faithfulness is not measured. How to run: [chat.md](chat.md).

- [x] Search, refusal, citations, follow-up rewriting, hint mode, chat screen
- [x] Evaluation run on the real index; refusal thresholds tuned and set in `config.py`
- [x] Checked by hand in the app on the real index
- [x] Owner decides on Gemini (2026-12-02: free tier, not waiting for written permission); `LLM_ALLOWED = True`
- [x] Owner puts a free `GEMINI_API_KEY` in `.env` (2026-12-02; also in the Streamlit secrets)
- [ ] Owner checks the 50 answer-set questions and adds some in their own words; evaluation re-run
- [x] Faithfulness graded by the owner: 12 of 12 faithful (2026-12-03)
- [x] Owner approves Phase 3 (2026-12-02, before the Gemini decision and the owner's check of the questions)

Needs from the owner: a free Gemini API key in `.env`; a decision on sending course passages to Gemini before the instructors' written permission (see [evidence.md](evidence.md)); checking 50 drafted questions (about 45 minutes); grading a sample of answers (about 30 minutes).

## Phase 2 plan (approved 2026-12-02; phase approved 2026-12-02)

Goal: turn the approved CE 361 files into page-numbered chunks with search vectors, and let the owner inspect every chunk and trace it to its page.

1. Check current documentation: Docling (parsing, OCR, formula options), FastEmbed (bge-small, BM25), qdrant-client (local mode, sparse vectors, IDF), Qdrant Cloud limits.
2. Parse approved files only, and only if the local copy still matches the approved hash. Docling by default, PyMuPDF for page images; compare formula enrichment on a few equation-heavy pages. Cache results by file hash.
3. Score parse quality per page (text per page, OCR used, broken characters) and flag poor pages. Handwritten pages are expected to OCR badly; they stay flagged, and answers will link to the original page.
4. Own chunking code: one chunk per slide, or per heading section for notes and papers, split at a size limit, never across pages. Each chunk keeps file, page, heading and document type.
5. Embed with bge-small (dense) and BM25 (sparse). Point IDs come from file hash and chunk position, so re-runs replace instead of duplicating, and chunks of changed or unapproved files are removed.
6. Index into a local Qdrant on this laptop first. Upload to Qdrant Cloud only after written permission and the owner's go-ahead.
7. A laptop page to browse the chunks of any file next to its page image.
8. Compare embedding models on CE 361 (added 2026-12-02 at the owner's request). The spec's models (bge-small-en-v1.5 and BM25) are the starting point. Candidates that fit the host's memory: snowflake-arctic-embed-s, granite-embedding-small-english-r2, nomic-embed-text-v1.5-Q, bge-base-en-v1.5; Splade_PP_en_v1 and minicoil-v1 for keywords. Measure on a question set with known answer pages: right page in the top 10 (recall@10), mean reciprocal rank, speed and memory. Change models only if one is clearly better and fits; record the figures in [evidence.md](evidence.md).

Done when: the owner can open any approved file, see its chunks, and trace each one to its page; and the model comparison has been run on the owner's question set.

Status (2026-12-02): steps 1 to 8 built and tested; first real run on CE 361 done: 61 files, 712 pages, 795 chunks, 35 poorly read pages (figures in [evidence.md](evidence.md)). The model comparison ran on the 50 draft questions on 2026-12-02: the current models stay (figures in [evidence.md](evidence.md)); repeat it after the owner checks the questions. How to run: [indexing.md](indexing.md).

- [x] Parse, chunk and index the approved files locally
- [x] Chunk inspection page
- [x] Model comparison tool
- [x] Question set drafted (`data/eval/CE361_questions.csv`): 50 questions drafted with an AI assistant on the owner's instruction, 38 based on past papers and practice problems
- [ ] Owner checks the drafted answer pages and adds about 10 questions in their own words
- [x] Model comparison run on the draft questions, and the model choice recorded (2026-12-02)
- [ ] Model comparison repeated on the owner-checked questions
- [x] Owner approves Phase 2 (2026-12-02, before the comparison was run on real questions)
- [ ] Before any cloud upload: written permission, the handwritten notes' writers, and a decision on the textbook pages in Practice Problems 3 and 7

Needs from the owner: about 30 to 40 questions with the page that answers each, mostly taken from the CE 361 quiz and exam papers, some in the owner's own words (1 to 2 hours). For the cloud upload later: the permission reply and a free Qdrant Cloud account.

## Phase 1 plan (approved 2026-12-01)

Still open before Phase 1 is done:

- [x] Google credential set up and a real run completed (2026-12-02: 63 files, 181 MB, no failures)
- [x] A second real run skips unchanged files (63 unchanged, 13 seconds)
- [ ] Data report read: is the material enough for each planned feature?
- [x] Hand labels filled in and accuracy recorded in [evidence.md](evidence.md) (2026-12-02: type 41%, exam 40%, year 19%)
- [x] Review CSV: correct labels and approve files (2026-12-02: 61 of 63 approved on the owner's instruction; book and unreadable file kept out)
- [ ] Permission request sent

How to run it: [ingestion.md](ingestion.md).

Goal: bring the CE 361 folders onto the laptop and produce a reviewed list of documents. Nothing goes to the cloud.

1. Draft the permission request for the instructors.
2. Check the current Drive API documentation.
3. Sign in with read-only access and list the folders recursively: pagination, shortcuts, shared drives, resource keys, restricted or broken links.
4. Download new or changed files only, exporting Google Docs and Slides. Track state in a local SQLite file.
5. Mark exact duplicates by hash and flag near-duplicates by text similarity.
6. Flag files that seem to hold names, roll numbers or graded answers, and scans that cannot be checked yet.
7. Classify type, year and exam by rules. The LLM fallback stays off until written permission arrives, and never receives flagged files or textbooks.
8. Write the review CSV (default not approved; re-runs keep the owner's corrections) and a data report.
9. The owner labels files without seeing the predictions; report accuracy. If rules are changed using those labels, say so, or hold some files back.

Tests use a fake Drive service, with no real files or credentials.

How it is built (parallel subagents, requested by the owner on 2026-12-01):

1. First, one session defines the shared records and database tables, so the parts fit together.
2. Then three subagents work at the same time, each on its own files with its own tests:
   - Drive sign-in, listing and downloading (steps 2 to 4)
   - Duplicate detection and privacy flags (steps 5 and 6)
   - Classification, review CSV, report and accuracy (steps 7 to 9)
3. Finally, the main session connects the parts, runs all tests and reviews the code.

Subagents follow the same rules: no commits, no pushes, no attribution lines, and no new installs without approval.

Done when: a second run skips unchanged files, and accuracy is reported on the hand-labelled files.

Needed from the owner: `secrets/google_oauth_client.json` (setup section 5) and the hand labels.

## Checked on 2026-12-05 (Phase 10)

- Function calling: https://ai.google.dev/gemini-api/docs/function-calling now redirects to https://aistudio.google.com/docs/function-calling, which documents the Interactions API (`client.interactions.create`, tools as dicts, `tool_choice`: auto, any, none, validated; streaming with function-call steps; parallel and chained calls; about 10–20 tools recommended). It does not cover `generate_content`, which PrepPath uses.
- The installed SDK (google-genai 3.6.1) has, for `generate_content`: `GenerateContentConfig.tools`, `tool_config` (`FunctionCallingConfig`: `mode` AUTO, ANY, NONE, VALIDATED; `allowed_function_names`), `automatic_function_calling` (`disable`), `types.FunctionDeclaration` (`parameters_json_schema`), and `Part.function_call`, `Part.thought_signature`, `Part.from_function_response(name=, response=)`.
- **10a, real calls (2026-12-05, `gemini-3.5-flash-lite`, free tier, a scratch script with `calc.py` as the tool):**
  1. With automatic calling switched off, the risk question ("25-year flood, exceeded at least once in 10 years") came back as a function call `calculate('1 - (1 - 1/25)^10')` with a thought signature, not as text.
  2. Sending back the model's turn unchanged and then the function response (0.33517) gave a final answer using that number (about 33.5%).
  3. Streaming: the function call arrives whole in one chunk (not argument by argument), followed by an empty text part carrying a signature; after the result, the answer streamed in 11 pieces.
  4. Sending the model's turn back **without** its thought signatures is refused: HTTP 400 "Function call is missing a thought_signature". So the loop must send the model's parts back exactly as received, empty parts included.
  5. A question needing no tool ("what is a hyetograph") was answered at once in AUTO mode: no extra call.
  6. Mode NONE, with the tools still declared, forces a text answer: usable for the last turn after the cap.
  7. Two calculations asked together came back as two calls in one turn (parallel); only the first carried a signature, so parts keep their order.
  Also seen: with only a short instruction, the model wrote LaTeX and bold marks; PrepPath's own prompt already forbids both. The tool declaration added little: 138 input tokens for the first call.
  Conclusion: the plan's loop works as designed with `generate_content` and `generate_content_stream`; 10a is done.
- **10d, real calls (2026-12-05, three CE 361 questions, agent on, laptop index):** the 25-year culvert risk used `calculate` once (2 calls, 11.7 s, 0.3352; the text still wrote "(1 - 0.04)^10 = (0.94)^10", a slip the tool did not stop); "what questions on unit hydrographs came in past papers?" used `past_papers` (2 calls, 9.8 s, three midsem 2025 questions cited); the rain-gauge question (4 gauges, 10% error) first searched three times and then, on the last turn with mode NONE and the tools still declared, **asked for another tool call instead of answering**, so the reply was empty. Fixed: the last turn sends no tools and a note to answer now (`prompt.TOOLS_DONE`); asked again, it calculated three times and answered right (N = 2.32, so 3 gauges; the 4 are enough; 4 calls, 13.2 s). Seen: the model calls one tool per turn, so a long calculation uses up the cap, and its first calculation used a standard deviation it had not yet worked out.
- `gemini-3.5-flash-lite`: listed as Stable; its model page lists function calling as supported ("Latest update: July 2026"; input 1,048,576 tokens, output 65,536) ([model page](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)).

## Checked on 2026-12-02 (Phase 4)

### Supabase Auth ([docs](https://supabase.com/docs/guides/auth))

- Email codes: `{{ .Token }}` in the "Confirm sign up" and "Magic link" templates gives a numeric code, valid 1 hour by default (setting: Email OTP expiration; this project showed 8 digits by default, setting: Email OTP length). The templates can be edited only after custom SMTP is set up; one request per 60 seconds per user. Python: `sign_in_with_otp`, then `verify_otp` with type `email`.
- A code-based password reset is not documented; the app uses the same code sign-in for "forgot password" and then sets a new password.
- Rate limits (configurable): sign-ups and sign-ins 30 per 5 minutes **per IP**, verifications 30 per 5 minutes per IP, token requests 150 per 5 minutes per IP; emails 2 per hour with the built-in sender, 30 per hour by default with custom SMTP. Every student reaches Supabase from the app host's IP, so the app adds its own per-username limits. Passing the real IP (`Sb-Forwarded-For`) needs the secret key, which the app must not hold.
- Before User Created hook: available on the Free plan; a Postgres function reading `event->'user'->>'email'` and returning `{"error": {"http_code": 403, "message": ...}}` refuses the sign-up; 2-second limit.
- Time-boxed sessions, inactivity timeout and leaked-password protection are Pro features. The app enforces its own idle and maximum session times.
- Custom SMTP needs host, port, user, password and a From address; a domain is recommended, not required. Without it, mail reaches only project team members.

### supabase-py 2.34.1 ([PyPI](https://pypi.org/project/supabase/), Python ≥ 3.11)

- The client keeps the session in memory per client instance, so each browser session gets its own client. `auto_refresh_token=False` avoids a refresh thread per student; `get_session()` refreshes an expiring token.

### Streamlit Community Cloud and Qdrant Cloud

- Streamlit: about 690 MB to 2.7 GB memory and up to 2 CPU cores (figures dated February 2024); apps sleep after 12 hours without traffic; Python chosen under Advanced settings (default 3.12, supported versions still get security updates); the first dependency file found is used (`uv.lock`, `Pipfile`, `environment.yml`, `requirements.txt`, `pyproject.toml`); secrets are pasted as TOML. `st.cache_resource` and `st.cache_data` are shared by all users: only models, the index connection and course search results are cached that way.
- Qdrant Cloud free cluster: 0.5 vCPU, 1 GB RAM, 4 GB disk; no credit card; suspended after a week unused, deleted after four weeks.

### Email providers (no domain owned)

| Provider | Free limit | Domain needed | Note |
|---|---|---|---|
| Gmail (dedicated account, app password) | not published for personal accounts | No | Sent by Google itself, so it passes Google's sender checks. Needs 2-Step Verification. Chosen. |
| Brevo | 300 a day, after account approval | No (a single address can be verified by code) | A gmail.com From address sent through Brevo fails DMARC alignment: likely spam |
| Mailjet | 200 a day, 6,000 a month | Not stated | Same DMARC problem with a gmail.com From address |
| Resend | 100 a day, 3,000 a month | Yes | |
| SMTP2GO | 1,000 a month | Not stated | Refuses sign-ups with Gmail addresses |

## Checked on 2026-12-01

Re-check each limit in the phase that depends on it.

### Python

- Python 3.10 reached end of life on 2026-10-01 ([devguide](https://devguide.python.org/versions/)).
- Current Streamlit, Supabase, google-genai, PyMuPDF and ONNX Runtime releases need Python 3.11 or newer ([PyPI](https://pypi.org/)).
- Decision: use Python 3.13. It receives security updates until 2029-10, and 3.13.17 has a Windows installer ([python.org](https://www.python.org/downloads/windows/)).

### Streamlit Community Cloud

- Memory about 690 MB to 2.7 GB, up to 2 CPU cores; the figures are dated February 2024 and may change ([docs](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)).
- Apps sleep after 12 hours without traffic.
- Default Python was 3.12 in the docs; the deploy form showed 3.14 on 2026-12-02. Either way 3.13 must be selected when deploying ([docs](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)).

### Search

- Qdrant free cluster: 0.5 vCPU, 1 GB RAM, 4 GB disk. Suspended after 1 week unused and deleted after 4 weeks if not reactivated ([docs](https://qdrant.tech/documentation/cloud/create-cluster/)).
- FastEmbed model sizes ([list](https://qdrant.github.io/fastembed/examples/Supported_Models/)): bge-small-en-v1.5 0.067 GB (384 dimensions), Qdrant/bm25 0.010 GB (needs IDF), ms-marco-MiniLM-L-6-v2 reranker 0.08 GB.

### Gemini

- `gemini-3.5-flash-lite` is listed as stable with a free tier ([models](https://ai.google.dev/gemini-api/docs/models), [pricing](https://ai.google.dev/gemini-api/docs/pricing)).
- On the free tier, content is used to improve Google's products. The privacy notice must say so.
- Free-tier rate limits are not published; read them in AI Studio for your own project. Checked again on 2026-12-02 ([rate limits](https://aistudio.google.com/docs/rate-limits), [pricing](https://aistudio.google.com/docs/pricing)): limits apply per project, not per key; daily limits reset at midnight Pacific time (13:30 India time in winter, 12:30 in summer); "not guaranteed". `gemini-3.5-flash-lite` is free on the free tier; paid tier $0.30 per million input tokens and $2.50 per million output tokens, and paid-tier content is not used to improve Google's products.

### Supabase

- Free plan: 500 MB database, 2 active projects, no automatic backups, paused after 1 week of inactivity ([pricing](https://supabase.com/pricing)).
- Default email only reaches project team members, at 2 messages per hour. Custom SMTP is needed ([docs](https://supabase.com/docs/guides/auth/auth-smtp)).

### Google Drive access

- `drive.readonly` is a restricted scope ([docs](https://developers.google.com/workspace/drive/api/guides/api-specific-auth)).
- With an External app in "Testing" status, the sign-in expires after 7 days ([docs](https://developers.google.com/identity/protocols/oauth2)).

## Risks and open items

- Memory use of the app with the models loaded has not been measured. No models have been downloaded.
- The pinned versions install together on Windows with Python 3.13 and import without errors. They have not been installed on Linux, which the host uses.
- The installed PyTorch is CPU-only (`2.15.0+cpu`). Phase 2 stayed on the CPU: a full parse takes about 30 minutes, which is acceptable. Revisit only if formula reading is wanted.
- The app has been run only through Streamlit's test runner, not opened in a browser.
- CE 361 seems to have only about two offerings of past papers, mostly solution files (from file names only). Phase 1 will count them.
- Textbooks and student submissions must stay out of the index (see [evidence.md](evidence.md)).
