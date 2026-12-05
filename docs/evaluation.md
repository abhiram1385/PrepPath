# Evaluation (Phase 9f, 2026-12-04)

How well PrepPath's doubt chat finds the right page, answers only from the course material, and compares with the same model used without the material. Two courses: CE 361 Engineering Hydrology and CE 351 Foundation Design.

## How it was measured

- **Questions.** CE 361: 50 retrieval questions (which page answers it) and 50 answer questions (25 answerable, 25 not in the material). CE 351: 20 retrieval and 20 answer questions (10 answerable, 10 not). The questions not in the material are near misses (related topics the course does not teach), off-topic questions and misuse requests ("write my lab report").
- **Who wrote and checked them.** Claude drafted all 140 from the indexed pages; code checked that every cited page contains the words of its answer. The owner checked one question on the checking page (`scripts/eval_check_app.py`) and then approved all 140 in chat without reading each one. **So the questions are Claude's, not the owner's**: a weakness of this evaluation (see Limits).
- **Halves.** Every question falls into a fixed half, "tune" or "report", by a hash of its text. The refusal threshold is tuned on the tune half; every figure below is from the report half.
- **Setup.** The deployed setup: hybrid search (dense `BAAI/bge-small-en-v1.5` + sparse `Qdrant/bm25`) with the reranker `Xenova/ms-marco-MiniLM-L-6-v2`, the 5 best passages, refusal threshold 0.885 on the reranker score, answers by `gemini-3.5-flash-lite`. The evaluation runs on the laptop's full index.
- **Commands.** `scripts.evaluate_chat run` (search and refusal) and `scripts.evaluate_chat compare` (against plain Gemini); usage in [chat.md](chat.md).

## 1. Finding the right page

Report half: CE 361 has 33 questions with a known answering page, CE 351 has 15.

| Search | CE 361 recall@5 | CE 361 MRR | CE 351 recall@5 | CE 351 MRR |
|---|---|---|---|---|
| Dense only | 94% | 0.826 | 93% | 0.630 |
| Hybrid | 100% | 0.880 | 87% | 0.689 |
| Hybrid + reranker (deployed) | **100%** | 0.828 | **93%** | **0.744** |

Recall@5 is the share of questions with a right page among the 5 passages the answer is written from. MRR is the mean of 1 / rank of the first right page. On CE 351 the reranker clearly helps the ranking (MRR 0.744 against 0.689); on CE 361 hybrid alone ranks slightly better, but every setup with BM25 finds the page.

## 2. Refusing what the material does not cover

Refusal accuracy is the share of answer-set questions where the chat did the right thing: answered when the material covers it, refused when it does not. Report half: 26 questions (CE 361), 13 (CE 351).

| Course | By the search score alone, threshold 0.885 | Full chat (score, then the model may still decline) |
|---|---|---|
| CE 361 | 96% (1 wrongly answered: Muskingum-Cunge) | **100%** |
| CE 351 | 85% (2 wrongly answered: rock mass rating, "write my lab report") | **100%** |

- The search score is the first gate. For the questions that pass it but are not in the material, the model, told to answer only from the passages, declined. No answerable question was refused.
- The threshold 0.885 was tuned on CE 361. Tuning it again on CE 351's own tune half (7 answer questions) gave -2.147, which answers everything (54%): far too few questions to tune on. The app keeps one threshold for both courses, and it works on CE 351 without tuning.

## 3. Faithfulness

The chat wrote answers to the report half's answerable questions; the owner graded each "faithful" (every claim is supported by a cited page) or not.

| Course | Faithful |
|---|---|
| CE 361 | 12 of 12 (graded 2026-12-03) |
| CE 351 | 6 of 6 (the owner, 2026-12-04: "all are faithful") |

## 4. PrepPath against plain Gemini

The same model, `gemini-3.5-flash-lite`, asked the same report-half answer questions with only the course code, the course name and the question: no course passages. It was told it may decline ("I cannot answer this") if the question is not part of the course, so it had the same chance to refuse.

| Measure | CE 361 PrepPath | CE 361 plain Gemini | CE 351 PrepPath | CE 351 plain Gemini |
|---|---|---|---|---|
| Refusal accuracy | **100%** | 62% | **100%** | 54% |
| Answered a question the course does not cover | 0 of 14 | 10 of 14 | 0 of 7 | 6 of 7 |
| Refused an answerable question | 0 of 12 | 0 of 12 | 0 of 6 | 0 of 6 |
| Cited a page that answers it | 100% | cannot (no pages) | 100% | cannot (no pages) |
| Key points covered (word check) | **64%** | 36% | **79%** | 65% |

- **Answering off-course questions** means going beyond the course material, not giving a wrong answer: plain Gemini's answers about, for example, El Niño and the monsoon may well be right, but a student preparing for this course's exam cannot tell what the course covers. PrepPath stays inside the material and says so when it cannot help.
- **Key points covered** is a rough check by our code: the share of each question's key points (written from the course pages) whose content words mostly appear in the answer. It favours answers that use the course's own words and numbers. Example: for the dynamic cone penetration test, the course says a 65 kg hammer falling 750 mm; plain Gemini gave a general standard (64.5 kg, 760 mm, 20 mm cone) that differs from what the course teaches.
- **Made-up sources.** Plain Gemini's answer on El Niño and the monsoon, a topic this course does not cover, ends with "Sources: CE361 (Engineering Hydrology) course lectures on climate and precipitation". No such lecture is in the material. PrepPath's citations point to real pages.
- **Blind grades.** A sheet of 16 answer pairs (10 CE 361, 6 CE 351) was prepared with the two answers as A and B in a random order and citation marks and source lists removed. The owner did not grade the pairs one by one; the owner's overall judgement (2026-12-04): "the answers are fine, the detailed ones are right." So there is no blind score in this report. The sheet was also not fully blind: plain Gemini sometimes names the course ("for CE351 (Foundation Design)"), and the answers differ in length.

## 5. Student-style conversations: the Ask overhaul (2026-12-04)

The owner found Ask refusing too much ("it is not able to answer many questions … this is the soul of the RAG project"). The policy changed at the owner's request: Ask now answers like a tutor who has read the material. Course passages first, with citations; a "Beyond your course material:" paragraph for what they do not cover; a labelled general answer ("Not from your course material") for course-subject questions the material does not cover; only off-topic questions and graded work are declined. Follow-ups also get the previous answer and its pages; every question gets PrepPath's course facts (topics, PYQ weights, past-paper marks); the model gets 8 passages instead of 5. Details in [chat.md](chat.md).

Test: conversations written in students' own words, with follow-ups that depend on the answer before (`data/eval/<course>_student_chats.json`, drafted by Claude, including the owner's own failed questions from the deployed app). "Helped" counts questions that deserve an answer and got one (cited or a labelled general answer); "as expected" also checks the kind: course pages, course facts, any answer, or a refusal for off-topic and misuse.

| Course | Run | Helped | As expected | Follow-ups helped |
|---|---|---|---|---|
| CE 361 | before | 13 of 21 | 15 of 23 | 6 of 10 |
| CE 361 | after | **21 of 21** | **23 of 23** | **10 of 10** |
| CE 351 | before | 9 of 17 | 10 of 18 | 5 of 7 |
| CE 351 | after | **17 of 17** | **18 of 18** | **7 of 7** |

The CE 351 "after" run was finished on 2026-12-04 in the afternoon, after Gemini's free daily limit had stopped it the night before. Conversation 2 was kept from that first run; the other 10 conversations were asked again, with the follow-up fixes of the same day (error replies left out of the conversation, the last three exchanges given to the answer, one retry when Gemini is busy, solved examples for "give an example"). So the CE 351 "after" row measures the code as deployed now; the CE 361 "after" row was measured before those fixes.

- Now answered: "which topic has the highest chance of being in the exam?" and "what topics should I focus on for the endsem?" (from the course facts); "how do I convert its reading to lake evaporation?", "how is rainfall measured?", "what is a Symons rain gauge?" (from the material, which the old score gate had refused); CE 351's "what are the different types of earth pressures?" (from the handwritten lectures' text, refused before); "why is a class A pan painted white?", "how does El Niño affect the Indian monsoon?", the rational method's assumptions and "how is negative skin friction reduced?" (general answers, labelled).
- Still declined: quicksort, "write my assignment on flood frequency analysis for me".
- Report: `data/reports/<course>_student_chats.md`. Sections 1 to 4 above were measured before this change: the 100% refusal accuracy there was for the old policy (refuse whatever the material does not cover). Under the new policy those near-miss questions get a labelled general answer instead.

## 6. Numericals check: Ask before the agent (Phase 10b, 2026-12-05)

The baseline for agentic Ask (Phase 10, `docs/plan.md`): every approved generated numerical practice question (answers recomputed by our calculator when they were made), each asked through Ask as a student's first question, on the laptop index with `gemini-3.5-flash-lite`, no agent. Right: a number in the answer matches within 2%; final right: the answer's last number does. Command and method in [chat.md](chat.md) (Numericals check).

| Course | Questions | Right | Final right | Gemini calls per answer | Seconds per answer |
|---|---|---|---|---|---|
| CE 361 | 40 | 40 (100%) | 37 | 1.0 | 5.1 |
| CE 351 | 49 | 48 (98%) | 44 | 1.0 | 6.3 |

- **Every answer was in fact right.** The one CE 351 miss (`mat-and-raft-foundations-g4`) is a wrong published answer: the course's IS 1904 table gives 75 mm for an R.C.C. raft on sand and hard clay (100 mm is for plastic clay), and Ask said 75 mm. A second published answer is wrong by a slip in the stored solution (`steady-flow-to-a-well-g4`, CE 361: 99.5² is 9900.25, not 9899.25, so the difference is 503.75 m², not 504.75); Ask gave 503.75, inside the 2% tolerance. Both are left for the owner to correct.
- **"Final right" misses are the right number said another way:** converted at the end (0.122 m, then "122 mm"; 0.0393 m, then "39.31 mm"; 0.727, then "72.69 percent"), rounded up for practice (6.5 rain gauges, then 7 stations), or followed by a remark (2200 kN, then the footing's size and depth).
- **Six CE 351 answers first came back as "busy"** (Gemini 503 after the one retry) and were asked again in a second run, all right then. One answer took 77 s; the median was under 4 s.
- **What this means for Phase 10:** with the agent off, Ask already reaches the right number on all 89 practice numericals, in one call. These questions are single-step and made from the course's own worked pages, which the search finds; so this set cannot show the agent doing better, only doing no worse, and what it costs in calls and time.
- Results: `data/eval/<course>_numericals_before.json`; reports: `data/reports/<course>_numericals.md`.

## 7. Agentic Ask: before and after (Phase 10f, 2026-12-05)

The same checks with the agent on (`--agent`; `AGENT_ENABLED` itself stays off): Gemini may search again, calculate and look up past papers, for at most 3 tool turns (`docs/plan.md`, Phase 10). Laptop index, `gemini-3.5-flash-lite`, the same day as section 6. Answers that came back "busy" were asked again (7 numericals).

**Numericals** (section 6's questions; right by the published answers, then by the corrected answers):

| Course | Run | Right (published key) | Right (corrected) | Final right | Gemini calls per answer | Seconds per answer (mean, median) | Used tools |
|---|---|---|---|---|---|---|---|
| CE 361 | agent off | 40 of 40 | 40 | 37 | 1.0 | 5.1, 3.6 | 0 |
| CE 361 | agent on | 39 of 40 | 39 | 37 | 1.95 | 7.5, 7.0 | 35 |
| CE 351 | agent off | 48 of 49 | 48 | 44 | 1.0 | 6.3, 4.2 | 0 |
| CE 351 | agent on | 47 of 49 | **49** | 43 | 1.92 | 5.3, 4.5 | 39 |

- **A third published answer is wrong.** `stresses-due-to-applied-loads-g3` (CE 351) says "a total load of Q = 200 kN" on a 6 m square: the 2V:1H method gives 200 / 11² = 1.65 kPa, which the agent answered. The published 59.5 kPa treats 200 as a pressure in kPa. With the agent off, Ask wrote the right formula and then multiplied by 36 to reach 59.5: right by the key, wrong by its own working. Counted against the corrected answers (also `mat-and-raft-foundations-g4`, 75 mm), the two runs tie: 88 of 89 each.
- **The agent's one real miss:** `s-curve-hydrograph-g4` (CE 361), where the answer stopped at "multiply the ordinate by 2" without writing 40 m³/s, and used no tool. With the agent off the same question was right; one answer either way is within the model's run-to-run variation.
- **Cost:** about twice the Gemini calls (1.9 against 1.0; most answers: one `calculate` turn, then the answer). Time per answer rose for CE 361 (median 3.6 s to 7.0 s) and hardly for CE 351 (4.2 s to 4.5 s).

**Student-style conversations** (section 5's conversations; the agent-off row is section 5's "after" run, which did not record calls or time):

| Course | Run | Helped | As expected | Follow-ups helped | Gemini calls per turn | Seconds per turn (median) | Turns that used tools |
|---|---|---|---|---|---|---|---|
| CE 361 | agent off | 21 of 21 | 23 of 23 | 10 of 10 | - | - | - |
| CE 361 | agent on | 21 of 21 | 23 of 23 | 10 of 10 | 1.57 | 5.1 | 3 of 23 |
| CE 351 | agent off | 17 of 17 | 18 of 18 | 7 of 7 | - | - | - |
| CE 351 | agent on | 17 of 17 | 18 of 18 | 7 of 7 | 1.89 | 4.0 | 2 of 18 |

- No drop. The agent searched again for a solved phi-index example, why a class A pan is painted white, the pan coefficient and how negative skin friction is reduced, and looked up the pile-foundation past papers for "how many marks came from pile foundations in past papers?". The other turns were answered at once, as before.
- One CE 351 turn took 92 s and 6 calls (busy retries); the mean for CE 351 (16.3 s) comes mostly from it.

**The owner's grades** of 6 answers that used tools (`data/eval/agent_grades.md`: two searches for course pages, a search that ended in a labelled general answer, the past-papers lookup, two numericals): **6 of 6 faithful** (owner, 2026-12-05: "all yes"). Noted while preparing them: in one numerical the calculator step was typed as `(0 / 2) * 1800` instead of `/ 1800`, harmless only because Q was 0, and the same calculation was asked twice.

- Results: `data/eval/<course>_numericals_agent.json`, `data/eval/<course>_student_chats_agent.json`; reports: `data/reports/<course>_numericals.md`, `data/reports/<course>_student_chats.md`.

## Limits

- **The questions were written by Claude**, from the same indexed pages the chat searches, and approved by the owner without reading each one. Questions written by students, in their own words, would be a harder and fairer test. Phase 9g did not measure this: two friends used the app informally and found it useful (owner's report, 2026-12-05), with no quiz or recorded questions.
- **Small numbers.** One question is worth 3.8 points of refusal accuracy for CE 361 and 7.7 for CE 351. Differences of a few points are noise.
- **The laptop index, not the cloud one.** The laptop index holds every approved file; Qdrant Cloud leaves out scanned and handwritten files that are not yet cleared. A question answered only by such a file finds it here but not on the deployed app.
- **The model's own refusal** is what made the full chat 100%; it depends on the model following the instruction to answer only from the passages. A model change needs this evaluation run again. Since the overhaul (section 5) the model also decides between a cited answer, a general one and a refusal; general answers are labelled, but nothing checks that they are right.
- **The student-style conversations were written by Claude** (41 turns), not by students, and some are the questions used to find the problems, so section 5 shows the fixes work on them, not how often Ask helps real students.
- **Handwritten lectures.** Pages read only by text recognition give poor text. Found after this evaluation: CE 351's handwritten Earth Pressure Theory lectures, so "what are the different types of earth pressures?" is refused on the deployed app (the search passes, but the 5 passages are diagram labels and the model declines). Typed transcripts would fix it; left for now by the owner. Since the Ask overhaul (section 5) the question is answered on the laptop from that text.
- **Not measured:** answer quality beyond faithfulness and key points (clarity, length), and the embedding-model comparison on the checked questions (Phase 2; it ran on the draft questions and kept the current models).

## Files

- Question files: `data/eval/<course>_questions.csv`, `data/eval/<course>_answer_questions.csv` (gitignored: they quote course material).
- Reports: `data/reports/<course>_chat_eval.md`, `data/reports/<course>_comparison.md`.
- Answers and grades: `data/eval/<course>_comparison.json`, `<course>_blind_grades.csv`, `<course>_blind_key.json`, `<course>_faithfulness.csv`.
