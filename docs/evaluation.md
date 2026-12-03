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

## Limits

- **The questions were written by Claude**, from the same indexed pages the chat searches, and approved by the owner without reading each one. Questions written by students, in their own words, would be a harder and fairer test. The 5-student test (Phase 9g) is where that happens.
- **Small numbers.** One question is worth 3.8 points of refusal accuracy for CE 361 and 7.7 for CE 351. Differences of a few points are noise.
- **The laptop index, not the cloud one.** The laptop index holds every approved file; Qdrant Cloud leaves out scanned and handwritten files that are not yet cleared. A question answered only by such a file finds it here but not on the deployed app.
- **The model's own refusal** is what made the full chat 100%; it depends on the model following the instruction to answer only from the passages. A model change needs this evaluation run again.
- **Not measured:** answer quality beyond faithfulness and key points (clarity, length), and the embedding-model comparison on the checked questions (Phase 2; it ran on the draft questions and kept the current models).

## Files

- Question files: `data/eval/<course>_questions.csv`, `data/eval/<course>_answer_questions.csv` (gitignored: they quote course material).
- Reports: `data/reports/<course>_chat_eval.md`, `data/reports/<course>_comparison.md`.
- Answers and grades: `data/eval/<course>_comparison.json`, `<course>_blind_grades.csv`, `<course>_blind_key.json`, `<course>_faithfulness.csv`.
