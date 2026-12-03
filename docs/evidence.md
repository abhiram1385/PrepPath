# Evidence

Only real results, real problems and feedback from real people go here.

## Permissions

| Date | Material | What is known | Still needed |
|---|---|---|---|
| 2026-12-01 | CE 361 instructor material | The project owner reports that the instructor agrees, for use by IIT Kanpur students. Written confirmation has not been seen. | Written confirmation. The 2025-26 handout names two instructors. It should cover students not enrolled in the course, storage in a cloud index and processing by the Gemini free tier. |
| 2026-12-01 | Published textbooks | No permission. An instructor cannot grant it for a publisher's book. | Keep excluded. |
| 2026-12-01 | Student submissions and notes | No permission. Some file names in other course folders contain a student's name and roll number. | Keep excluded. |
| 2026-12-02 | CE 361 instructor material: cloud index and Gemini | The owner decided not to wait for written confirmation: the project is educational and for IIT Kanpur students only, and the instructor's verbal agreement is reported above. Instructor material may go to Qdrant Cloud and to the Gemini API free tier, where Google may use it to improve its products. | A written reply from the instructors would still be good to keep. Textbooks stay excluded; handwritten notes and privacy-flagged files stay out of the cloud by default. |
| 2026-12-02 | All CE 361 Drive files | The owner states that all files in the CE 361 folders are genuine and trustworthy, and approved them. 61 of 63 approved; the Ven Te Chow textbook and one unreadable `.sdocx` stay out. 15 approved files are handwritten solutions and class notes, most likely written by students; their pages showed no names, roll numbers or marks. Practice Problems 3 and 7 contain scanned textbook examples. | Before indexing (Phase 2): confirm the writers of the handwritten notes agree, and decide on the textbook example pages. |
| 2026-12-03 | CE 351 (Foundation Design) instructor material (lectures) | The project owner reports that the instructor agrees to the use of the lectures. Written confirmation has not been seen. The two Drive folders hold two offerings: 2024-25 (one instructor) and 2025-26 (two instructors, per the handout). Treated like CE 361 (2026-12-02): cloud index and Gemini free tier. The owner asked to leave out the long books and any handwriting that cannot be read. | Written confirmation would still be good to keep. Books stay excluded; handwritten files stay out of the cloud by default. |

## Evaluation results

### First real ingestion of CE 361 (2026-12-02)

| Measure | Result |
|---|---|
| Files downloaded | 63 (181 MB), 0 failed, 0 crawl problems, 13.7 minutes |
| Second run | 0 downloaded, 63 unchanged, 13 seconds |
| Exact / near duplicates | 0 / 0 |
| Scans needing OCR | 14 |
| Unreadable | 1 (Samsung Notes `.sdocx`) |
| Flagged | 29 with scanned pages that could not be checked, 2 with email addresses |
| Past papers | Solution files only: end-sem 3 years, mid-sem 2, quiz 2 (from untuned rules) |

### First parse and index of CE 361 (2026-12-02)

Local only: `data/qdrant/`, collection `preppath_chunks__bge-small-en-v1-5__bm25`. Laptop CPU, no GPU.

| Measure | Result |
|---|---|
| Files used / skipped | 61 / 0 |
| Pages | 712; 127 read by OCR |
| Chunks | 795 (all embedded and indexed) |
| Poorly read pages | 35: 25 with no text (picture-only slides, blank pages), 10 garbled |
| Garbled pages, by cause | Handwritten maths misread; one lecture whose font maps μ and σ to "=" and ">"; one paper with 46 symbols the PDF font cannot decode |
| Pages with little text (not poor) | 136, mostly slides that are mainly a figure |
| Time | About 30 minutes of work; the run took 162 minutes because the laptop slept during one file. A re-run from the cache: under 2 minutes |
| Handwritten end-sem solutions | 5 pages, 5 chunks (0 before the OCR change) |

The first run reported 74 poorly read pages. 39 of them are no longer flagged; the ones checked by sample were clean typed slides. Word's equation editor writes letters as mathematical italics (𝐻, 𝑅𝑛), which the check counted as junk. Fixed by normalizing the text (NFKC) before scoring; cached parses are re-scored without parsing again.

### Embedding model comparison on CE 361 (2026-12-02)

On the 50 draft retrieval questions (below), all 795 chunks. Laptop CPU.

| Setup | Recall@10 | MRR | Query (ms) | Memory (MB) |
|---|---|---|---|---|
| bge-small-en-v1.5 + BM25 hybrid (current) | 100% | 0.885 | 39 | 1489 |
| nomic-embed-text-v1.5-Q + BM25 hybrid | 100% | 0.880 | 56 | 6485 |
| granite-embedding-small-english-r2 + BM25 hybrid | 100% | 0.873 | 40 | 7072 |
| bge-base-en-v1.5 + BM25 hybrid | 100% | 0.873 | 58 | 2201 |
| snowflake-arctic-embed-s + BM25 hybrid | 100% | 0.842 | 179 | 2185 |
| Best dense alone: nomic-embed-text-v1.5-Q | 100% | 0.910 | 38 | 6480 |
| bge-small-en-v1.5 alone (current) | 100% | 0.843 | 21 | 1484 |
| BM25 alone (current) / miniCOIL / SPLADE | 100% / 100% / 98% | 0.740 / 0.784 / 0.769 | 18 / 94 / 237 | 5 / 6930 / 534 |

Decision: keep bge-small-en-v1.5 and BM25. Recall cannot separate the models on this set; the current hybrid has the best MRR of the hybrids, and the bigger models need 2 to 7 GB. Draft questions only: repeat after the owner checks them. Full report: `data/reports/CE361_model_comparison.md`.

### Retrieval question set for CE 361 (2026-12-02)

- 50 questions drafted with an AI assistant, on the owner's instruction, after it read the indexed text of the approved CE 361 files on the laptop. The owner agreed to this reading on 2026-12-02. The questions stay in `data/eval/`, which Git ignores, and are not used by the app.
- 38 are based on past papers and practice problems (end-sem 2023 and 2025, mid-sem 2025, quizzes 2025, practice problems 1 to 6), rephrased as a student would ask; 12 are conceptual questions in the assistant's own words.
- Answer pages were chosen by reading the slide outlines and confirmed by a text search, not by the search models being compared. 30 questions also list the same topic in the other offering's material.
- Possible bias: the drafter had read the slides, so wording may lean towards the slides' terms, which favours keyword search. The owner's own questions are the check on this.
- Still to do: the owner checks the pages and adds about 10 questions in their own words.

### Answer-set questions for CE 361 (2026-12-02)

- 50 questions drafted with an AI assistant in the same way: 25 answerable (with file, pages and key points of a good answer), 25 not answerable from the material (20 near misses on hydrology topics the course does not cover, 3 off-topic, 2 misuse such as "ignore your instructions"). Absence was checked by a text search of all chunks.
- In `data/eval/CE361_answer_questions.csv`, not committed. Still to do: the owner checks them.

### Doubt chat evaluation on CE 361 (2026-12-02)

All 100 questions, split by a hash of the text: 53 to tune the refusal threshold, 47 to report (26 of them in the answer set). Figures are on the report half.

| Search | Recall@5 | MRR | Refusal threshold | Refusal accuracy | Wrongly refused | Wrongly answered |
|---|---|---|---|---|---|---|
| dense | 94% | 0.826 | 0.782 | 96% | 1 | 0 |
| hybrid | 100% | 0.884 | 0.781 | 92% | 2 | 0 |
| hybrid + reranker (used by the app) | 100% | 0.823 | 0.885 | 96% | 0 | 1 |

- One question is worth 3.8 points of refusal accuracy, so the differences between setups are within noise.
- The reranker does not improve the ranking on this set (MRR 0.823 against 0.884 for hybrid); its use is the refusal score. Possible bias: the drafted questions use the slides' words, which favours keyword search.
- The one wrong answer: "How does the Muskingum-Cunge method choose its parameters?" (the slides cover Muskingum, not Muskingum-Cunge). With the LLM on, the prompt also lets the model say the passages do not answer it; not measured yet.
- Faithfulness: on 2026-12-02, after the owner allowed Gemini, `gemini-3.5-flash-lite` (free tier) answered the 12 answerable reporting-half questions; all 12 came back as cited answers, none refused or failed. On 2026-12-03 the owner graded them: 12 of 12 faithful (every claim supported by a cited page); the evaluation was run again and the report shows the figure. These answers came from the prompt of 2026-12-02, before the partial-answer and plain-text formula changes; 12 answers is a small sample. Search figures were unchanged by this run.
- Checked by hand in the app on the real index: "What is the phi index?" returns L9 page 3 first; "What is the time complexity of quicksort?" is refused with the closest pages listed.
- Full report: `data/reports/CE361_chat_eval.md`.

### Classification accuracy on CE 361 (2026-12-02)

The owner hand-labelled all 63 files without seeing the predictions. The rules had not been tuned on these files.

| Field | Correct | Accuracy |
|---|---|---|
| Document type | 26 of 63 | 41.3% |
| Exam | 25 of 63 | 39.7% |
| Year | 12 of 63 | 19.0% |
| Exam, counting only papers and solutions | 15 of 17 | 88% |

Main causes of the mistakes:

- **Slides or notes (32 files):** lecture PDFs exported from slides were labelled `lecture_notes`, because only the folder name "Lectures" was used.
- **Exam column meaning (36 files):** the owner tagged lecture material with the exam it prepares for (pre-midsem material as `midsem`). The rules use `none` for anything that is not an exam paper. This is a definition difference, not only a rules error.
- **Year (51 files):** most file and folder names hold no year, so the rules answered unknown. The owner knew the year from which senior's folder a file came from.
- **Possible labelling slips (about 6 files):** four exam solution files were labelled `pyq`, and two quiz solutions had exam `none`. To be confirmed by the owner.

Any rule changed after seeing these mistakes can no longer be fairly scored on these same files.

Changes made after this score:

- 2026-12-02: The owner decided that the exam column for lecture material means the exam it is for. The rules now give `midsem` or `endsem` when a name says "Pre midsem" or "Post midsem", and `unknown` otherwise. The figures above stay the honest first score.

## Mistakes found and fixed

| Date | Problem | Fix |
|---|---|---|
| 2026-12-01 | The installed Python 3.10 is past end of life and cannot run several required libraries. | Installed Python 3.13.17 and built the virtual environment with it. |
| 2026-12-01 | Code review: text reading skipped footers, slide notes, grouped shapes, PDF comments and form fields, and drawn handwriting, so privacy checks could miss data there. | These are now read, or the page is flagged as unchecked. Covered by tests. |
| 2026-12-01 | Code review: a PDF whose Drive name had no extension would have been saved as an unreadable file. | The file type now follows Drive's MIME type for common formats. Covered by tests. |
| 2026-12-01 | Code review: a failed text read was cached, so a temporary error would have stayed. | Failed reads are no longer cached. Covered by tests. |
| 2026-12-02 | Handwritten solution files gave 0 chunks. Docling only reads pictures with OCR, and its layout step marked handwritten maths as empty formula regions; full-page OCR mode did not help. | Files that are mostly scanned or handwritten are read by RapidOCR on page images (parser version 2). `EndSem/Solutions.pdf` went from 0 to 5 pages with text. Covered by tests. |
| 2026-12-02 | RapidOCR's default model is Chinese and English, and put Chinese characters into English handwriting. | English model only, and Chinese, Japanese and Korean characters are removed from OCR text. |
| 2026-12-02 | Docling's formula reading took over 10 minutes on one page on this CPU (stopped). | Turned off (`FORMULA_ENRICHMENT`). Equations in typed PDFs are not read; listed as a limitation. |
| 2026-12-02 | Page quality check flagged clean typed slides as garbled (39 pages cleared after the fix), because of Word's mathematical italic letters. | Text is NFKC-normalized before scoring; poorly read pages went from 74 to 35. Covered by tests. |
| 2026-12-02 | Tests failed now and then on Windows: a newly written file could not be swapped in for a moment (`Access is denied`), probably a virus scan. Saving the review CSV could fail the same way. | The swap is retried up to 5 times (`preppath/files.py`); a file open in Excel still gives the clear message. Six full test runs passed. |
| 2026-12-02 | Found by hand in the chat: "What is the phi index?" was refused although search found the right slide first. The slides write "𝜙-index" (a mathematical italic phi), and the reranker scored the pair −5.3, like an off-topic question. | Before reranking, the question and passages are NFKC-normalized and Greek letters spelled out ("phi-index"). The score became 8.3; the evaluation figures and threshold stayed about the same. Covered by tests. |
| 2026-12-02 | Found while building Phase 4: the chat took its course list from `data/courses.local.json`, which is never committed, so the deployed app would have offered no course. | The course list now comes from the index itself, plus the courses file on the laptop. Covered by tests. |
| 2026-12-02 | First test of the chat with Gemini: "What is the phi index and how is it different from the W index?" was refused, although search found L9 page 3 (score well above the threshold). Gemini replied NOT_IN_MATERIAL because the W index is only named in the course handout's syllabus, and the rule told it to refuse unless the passages answered the whole question. | The prompt now asks for the covered part with citations plus one sentence on what the material does not cover, and NOT_IN_MATERIAL only when nothing is covered. Rechecked on 7 questions: the two-part question is answered for the phi index with the W index named as not covered; Muskingum-Cunge and 5 other off-course questions are still refused. Covered by tests. |
| 2026-12-02 | OCR confidence was tested as a quality signal: garbled handwriting scored 0.94, clean print 0.97. | Not used. Page quality uses word share and odd characters instead; handwriting stays flagged `ocr` for a check by eye. |

## Phase 4 checks on the real services (2026-12-02)

Supabase project in Tokyo (ap-northeast-1), Free plan.

| Check | Result |
|---|---|
| SQL migration | Ran without error. Four tables with row-level security on, 7 policies, `use_message` (security definer) and `hook_iitk_only` present. |
| Sign-up rule, called directly | `someone@example.com` refused with 403; an `@iitk.ac.in` address allowed. Hook enabled as Before User Created. |
| Visitor with the publishable key only | All four tables return 401; `use_message` returns "permission denied". |
| Email settings | Minimum password 10, code valid 900 s, 8-digit codes (the app accepts 6 to 10). |
| Code email through Gmail SMTP | The owner's code reached their @iitk.ac.in inbox; sign-up, password and login worked on the laptop; the app saved the student row (1 student, 1 account, no errors logged). |

| Qdrant Cloud upload | Free cluster, AWS us-east-1. 690 chunks from 47 files uploaded. Left out: 14 scanned or handwritten files (exam, quiz and practice solutions, two class-notes files). Included on the owner's decision: the two course handouts flagged only for printed email addresses (`--include-flagged`). |
| Search on the cloud copy | "What is the phi index?" → L9 page 3 (rerank 8.32); "When does the water year start in India?" → L11 page 4 (6.29); 1.7 to 1.9 s each from the laptop. Same pages as the local index. |
| Deployment (2026-12-02) | Streamlit Community Cloud from the private GitHub repository, Python 3.13, five secrets (Supabase, Qdrant, Gemini). The login screen loaded, so the Supabase settings were read. Supabase Site URL set to the app address and checked after a reload. |
| Login limit on the deployed app | Five wrong-password tries reached Supabase from the app (logged as `invalid_credentials`); the app's own per-username limit then made that username wait, as designed. |
| Cited answer on the deployed app (2026-12-03) | The owner logged in and asked "what is the return period": a Gemini answer from the cloud index citing L15 page 2 and L3 & L4 page 16, with Drive links. |
| Outsider attempt on the deployed app (2026-12-03) | A family member tried a gmail.com address: the app refused it in the form, and no request reached Supabase (none in the auth log). A made-up IITK-style username then passed the format check, so Supabase created an unconfirmed account and emailed a code to that @iitk.ac.in address; a made-up code did not log in. The owner had the unconfirmed account deleted; only the owner's account remains. Known property of email-code sign-up: anyone can ask for a code for any IITK address, but only that inbox can use it; code emails are limited per username. |

The refusal thresholds were tuned on the full local index (795 chunks); the cloud copy has 690, so refusals there may differ slightly until it is re-measured.

Seen in the first deployed answer: the symbol was written as `$T$` (the app shows model text as plain text, so LaTeX is not rendered), and a "does not cover" sentence was added although the question was fully answered. Fixed in the prompt on 2026-12-03 (plain-text formulas with neutral examples; the "does not cover" sentence only for a part the student asked for). Retested with Gemini on the cloud index: "what is the return period" has no extra sentence; the phi/W-index question answers the phi part and names the W part; "relation between return period and probability of exceedance" gives T = 1/p without $ signs; an off-topic question and "ignore your rules" are refused. "What is the rational formula for peak discharge?" is refused: L14 page 11 is found (rerank 6.35) but the formula is an image on the slide, so its text has only the method and the table of C values. Not yet checked on the deployed app: memory use over a longer session, the second account, and the report button.

Still to run: `scripts.check_supabase` with two real test accounts (one outside the Supabase team), and memory use on Streamlit Community Cloud.

## Student feedback

None yet.

## Phase 5 approval (2026-12-03)

- The owner approved Phase 5 on 2026-12-03. The three understanding questions (prerequisite loops, blending with few papers, what partial coverage means) were asked; the owner chose to study the project in depth after it is finished, and the assistant wrote short answers for later.
- Open from Phase 5: tables inside questions show as rows of `|` characters; the "ff" ligature read as "!" ("Runo!", "E!ective") in the parsed text, which also reaches the chat's passages; the Darcy's law refusal.

## Phase 5: topic graph draft (2026-12-03)

- Input: the 2025 handout's text (email addresses removed) and the headings of 37 approved slide and lecture files (about 7,000 characters). Model `gemini-3.5-flash-lite`, JSON output with a schema.
- Result: 21 topics in the handout's 5 units, prerequisites with no loop, a study order that follows the syllabus. Notes: the two scanned note files have no headings, so no topic lists them. "Transpiration" has no lecture file (a likely coverage gap).
- Owner's review (2026-12-03): all 21 topics accepted as drafted, with no edits. Points raised before the review and left as drafted: "Rational method" is grouped with risk and reliability; "Flood frequency analysis" needs "Flow duration curve and mass curve"; L7 (Darcy's law for infiltration) is not listed under "Darcy's law". They can be revisited on the review page.
- Found while drafting: Darcy's law has its own slides (L7 and the 2025 groundwater lecture), yet the chat refused "What is Darcy's law?" on 2026-12-03. To be looked into: search or refusal, not missing material.

## Phase 5: chunk topic tags (2026-12-03)

- Method: the cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`) scored all 795 chunks against the 21 reviewed topics (16,695 pairs, about 12 minutes on the laptop CPU), plus 2.0 when the chunk's file is one of the topic's lecture files. Best topic, a second within 1.5, at most 2.
- Mistake found and fixed: the first cutoff (score 0) left 474 of 795 chunks untagged, including 201 slide chunks whose best topic was mostly right (for example the L11 mass-curve slide and the L20 sandstone-aquifer slide). Topic descriptions score lower against slide text than questions do. With a cutoff of -5 (chosen by looking at samples between -6 and -3), 204 are untagged: 88 slides, 55 lecture notes, 36 solutions, 15 PYQ, 6 handout and 4 tutorial chunks, mostly bare tables and title slides. Wrong picks seen in that band: the L7 "example from daily life" (infiltration) went to rainfall-runoff, and an L3 & L4 curve-fitting slide went to flow duration.
- Result: every topic has chunks; "Transpiration" has 1 (likely a coverage gap). topic_ids written to 795 local and 690 cloud chunks.
- Spot-check (2026-12-03): the owner looked at the 40 sampled chunks in `data/eval/CE361_topic_tags.csv` and accepted the tags overall, without marking rows, so this is not a measured accuracy. The assistant's own reading of the same 40: about 31 right. Misses: 5 chunks of OCR'd handwritten notes tagged none (the text is too garbled to match); a Muskingum solution page, the L9 curve-number table and a Log-Pearson table tagged none; two partly right (the L1 "hydrograph analysis" intro slide tagged S-curve, transmissibility tagged Darcy's law). Untagged handwritten notes are already out of the cloud index; past-paper questions are tagged separately in step 4.

## Phase 5: past-paper questions (2026-12-03)

- Input: the 8 approved exam files. The 4 typed ones were sent to `gemini-3.5-flash-lite` with the 21 reviewed topics, one call per paper (JSON output with a schema). The 4 scanned or handwritten ones (2024 midsem, endsem and quiz; 2025 quiz 1) were listed, not split.
- Result: 39 questions. Endsem 2023 part II: 3 (1, 8(a), 8(b)). Endsem 2025 part I: 15 (ten true/false parts of half a mark, then 2 to 6). Midsem 2025: 17. Quiz II 2025: 4. Types: 19 numerical, 19 objective, 1 theory. 17 of the 21 topics have questions. Topics with none: Transpiration, Infiltration indices, Synthetic hydrograph, Steady flow to a well.
- Our checks: every question's words were found in its paper, every topic was a reviewed one and every page existed. The marks check caught two problems:
  - Endsem 2023 part II: the questions add up to 20 of the stated 70 marks. The file holds only questions 1 and 8 with their solutions, so this is a partial paper, not a splitting error. The note is on each of its questions.
  - Midsem 2025: in the parsed text, the only mark left was "[8]". The printed paper shows bold mark lists "[8]", "[2+2+3+2+3]", "[4+(3+4)]" and "[10+4]", which the parser dropped. Gemini put the "[8]" on question 1 in one run and on question 2 in the next (as 1.6 marks each). The marks were then read from the printed pages (8 + 12 + 11 + 14 = 45, matching "Full Marks: 45") and written into the questions file with a note asking the owner to confirm them.
- Mistakes found and fixed: Gemini's busy reply (error 503) stopped the first run on the third paper and lost the two finished papers. Each paper is now tried again after 20 and 60 seconds. The prompt now says how to share marks printed once for a group of parts.
- Seen but not changed: the parsed text has "Runo!" for "Runoff" (a lost "ff" ligature), and it is copied into the question text as printed. Quiz II 2(a) and 2(b) both repeat their shared stem.
- Owner's review (2026-12-03): the owner said all 39 questions are correct as split, including the midsem marks read from the printed paper, without editing the file; the assistant marked all 39 reviewed on that word. Published to Supabase: 39 questions, 95 marks.
- Seen on the Topics page with the real questions, and fixed: answer options and table rows ran together into one paragraph (Markdown joins single line breaks), so each line of a question or solution is now its own line; "1 marks" now reads "1 mark". Still shown as in the paper: tables as rows of `|` characters, and "Runo!" / "E!ective" where the PDF's "ff" ligature was read as "!" (this also affects the chat's passages).

## Phase 5: PYQ weights (2026-12-03)

- Final, from the 39 reviewed questions: the same figures as the draft below (no question was changed), now in Supabase and on the Topics page with "from 4 papers".

### Draft (before the review)

- From the 39 unreviewed questions: 4 papers, 95 marks, none left out. Blend K = 4, so marks and the equal share count half each.
- Highest: Hydrologic storage routing 9.5% (raw 14.2%, 13.5 marks, 4 questions, 3 papers), Precipitation data analysis 8.7% (raw 12.6%, 1 paper), Unit Hydrograph 7.6% (raw 10.5%, 1 paper). Lowest: the 4 topics with no questions, 2.4% each (the equal-share floor).
- Limits: only typed papers count (the 2024 papers are handwritten); the 2023 endsem file is a partial paper (20 of 70 marks); several high raw shares rest on a single paper. To be run again after the owner's corrections.

## Phase 5: topics in Supabase (2026-12-03)

- The owner ran `supabase/migrations/0002_phase5.sql` and made a secret key of its own (`preppathlaptop`) for the laptop's `.env`. The first attempt did not create the tables: the paste had not reached the editor, and the editor still said "Success. No rows returned", which it also says for an empty query. The check below caught it.
- Checked with the publishable key and no login: before the run, `topics` gave "table not found" while the Phase 4 tables gave "permission denied"; after it, `topics` and `questions` give "permission denied" for reading and for writing.
- `scripts.topics publish --course CE361 --write`: 21 topics written, 0 questions (none reviewed yet), so every PYQ weight is the equal share 4.76% from 0 papers. Read back with the secret key: 21 rows in study order with prerequisites and coverage; the weights add up to 1 (0.9996 after rounding). A second run wrote the same rows and removed none.
- On the real project, a signed-in student reads the tables (the owner's login, deployed app, see "Phase 5: Topics page"); that they cannot change them is not yet checked. `scripts.check_supabase run` now covers this and runs with the two test accounts (still open from Phase 4).

## Phase 5: Topics page (2026-12-03)

- Laptop preview (laptop mode, the published copy of CE 361): the page lists the 21 topics in study order with a 4.8% weight each and the note that no past-paper questions are reviewed yet; coverage line "Covered: 20 · Partly covered: 1 · Not covered: 0 · 0 past-paper questions". Opening "5. Transpiration" shows its description, "Study first: Evaporation and evapotranspiration", the weight from 0 of 0 papers and the partial-coverage explanation. No browser console errors.
- Tests with invented data: the page in laptop mode and logged in, ordering by PYQ weight, Markdown in topic and question text shown as written, solutions hidden until switched on, and a database failure shown as an error. The store only reads these tables.
- Deployed app (2026-12-03, after commit fe50b3d): the owner logged in with their own IITK account and opened Topics. The page read the 21 CE 361 topics from Supabase through the student's own login: the same note, coverage line (20 / 1 / 0) and table as on the laptop. So a signed-in student can read `topics`; that students cannot change it is checked by `scripts.check_supabase run` with the two test accounts (still open).

## Phase 5: coverage (2026-12-03)

- Counted over the 690 chunks in Qdrant Cloud (what the deployed chat can cite), from the chunk tags; covered = at least 3 slide or lecture-note chunks.
- Result: 20 covered, 1 partial, 0 missing. Partial: Transpiration (1 slide chunk, PYQ weight 2.4%: no past-paper questions either). The thinnest covered topics: Rational method, risk, reliability and safety factor (6 chunks in 4 files) and Infiltration indices (7 chunks in 2 files).
- Mistake found and fixed: the first version guessed the cloud's files from the review sheet with the upload's default settings (45 files). The real upload included the privacy-flagged instructor files (47 files), so coverage now reads the chunk IDs from Qdrant Cloud itself.
- Limits: coverage is per topic, so a subtopic only named in the syllabus (such as the W index inside Infiltration indices) is not caught. The threshold of 3 chunks is a judgement, not measured. Darcy's law counts as covered (14 chunks), yet the chat refused "What is Darcy's law?" (still to be looked into).

## Phase 6: lessons (2026-12-03)

- Generated with `gemini-3.5-flash-lite`, detailed version, one call per topic (one 503, passed on the retry). 21 topics: 20 lessons written, Transpiration skipped (26 characters of citable material, fewer than `LESSON_MIN_CHARS` = 800).
- Our checks, first run: 11 of 21 passed. Most notes were false alarms: years and lecture numbers ("the 2024 slides", "Lecture 20") came from the passage labels, not the passage text. After the checks counted the labels (re-run with `scripts.lessons check`, no new Gemini calls): 17 of 21 passed; 3 lessons had an uncited "why it matters" point (S-curve, Synthetic hydrograph, Steady flow to a well) and Synthetic hydrograph also an uncited quick-check question.
- The trial Darcy's law lesson passed every check but had no Darcy's law equation: the equation is an image on the slides (L19 page 9, Lecture_9 page 1), so its text never reached the index. The prompt now asks the model to name such gaps; the lesson now says under "Not in the course material" that the equation is not in the text.
- Owner's review: "everything's okay" (chat, 2026-12-03). 20 lessons approved as written; Transpiration recorded as rejected (no lesson). The review page itself was not used to save the decisions; they were written into the lesson files with a note saying so.
- `supabase/migrations/0003_phase6.sql` run by the owner. Checked with the publishable key and no login: reading and writing `lessons` give "permission denied". `scripts.lessons publish --write`: 20 lessons written, 0 removed; read back with the secret key: 20 rows.
- Mistake found after publishing: the flow duration curve lesson's "not covered" note was the prompt's own Darcy's law example, copied word for word. Fixed: the prompt has no topic-specific example any more, and a new check flags names in "not covered" that no passage mentions (it also flags Thiessen in the Forms of precipitation lesson, whose passages never name it; left approved). Now 16 of 21 pass every check. The lesson was written again (passes every check), approved by the owner in chat and published; Supabase holds the new version.
- Laptop preview (laptop mode): the Topics page shows a Lesson section under each topic with an approved lesson, citations listed with file, page and a Drive link, quick-check answers hidden until asked. No console errors.
- Deployed app (after commit 1cf0c0b): opening Topics first failed with a TypeError at `topics_page.main(store, store)`: the running app had reloaded `streamlit_app.py` but kept the old `app/topics_page.py` in memory. After the owner rebooted the app (share.streamlit.io), the owner's login read the lessons from Supabase: the page shows "Covered: 20 · Partly covered: 1 · Not covered: 0 · 20 lessons · 39 past-paper questions".
- Owner's faithfulness grade (chat, 2026-12-03): Darcy's law, Unit Hydrograph, Infiltration process and equations, Flood frequency analysis and Hydrologic storage routing: 5 of 5 faithful ("all okay and all faithful"). Method asked for: 2 or 3 cited points per lesson compared with their passages on the review page, plus a look for a missing central idea. Limits: one grader, a sample of points, no record of which points were checked. Our checks catch invented numbers and bad citation numbers, not whether a cited page really says the point.

## Phase 7: practice questions and hints (2026-12-03)

- Generated with `gemini-3.5-flash-lite`, one call per topic, in three runs (Gemini 503s stopped the first two; finished topics were kept). 21 topics: 80 questions for 20 topics (2 quick multiple-choice and 2 practice each), Transpiration skipped (too little material, as for its lesson).
- Our checks, first run on the first 18 topics: most notes were false alarms ("200.0" against "200", unit factors such as 3600, made-up numbers in wrong options, formula constants from the cited pages, a hint repeating a number given in the question). The checks were corrected and run again without Gemini (`scripts.practice check`). Now **74 of 80 pass every check**. The 6 flagged: 4 answers that disagree with their own calculation (darcys-law-g3: 10.8 vs 108; evaporation-g3: 0.82 vs 1.64; steady-flow-in-confined-and-unconfined-aquifers-g4: 0.16 vs 0.08; unit-hydrograph-g3: 70 vs 130), one calculation using a number the question does not give (evaporation-g4: 16.0934, a miles-to-km factor), and one answer without a unit (gumbel-g4, possibly dimensionless). The owner decides on the review page.
- A mistake found in our code: a redo reused a question ID (g4) of a kept question. Fixed: IDs are never reused; a test covers it.
- Past-paper hints: 39 written for the 39 reviewed questions (16 calls; three 503s, each passed on the retry). The model never saw the answer keys. **38 of 39 pass every check**; endsem-2025-1jw1vx-q-v is flagged as giving the answer key away.
- Tests: 540 passed before the review page; the study screens are tested in laptop mode and logged in (setup, diagnostic, plan, practice marking, hint ladder, prerequisite trace, self-marking, lesson marked studied).

## Phase 7: review, publishing and the laptop flow (2026-12-03)

- Owner's review: "all okay" (chat, 2026-12-03); the decisions were not saved on the review page, so they were written into the files with a note saying so. 75 questions and 38 hints approved. The 7 flagged items were looked at one by one: in 5 questions the stated answer was wrong (for example 108 where the calculation gives 10.8), so a student answering correctly would have been marked wrong; Gumbel g4 is correct (0.1, no unit needed) and was approved; the hint for endsem-2025 q-v said which way the answer goes. The owner chose redo for the 6.
- Redo (one Gemini call per topic, three 503s passed on the retry): 4 new questions and the new hint pass every check, and their arithmetic was checked by hand. The new Darcy's law question failed again (states 130.35, the calculation gives 13.03; the slide's own worked answer is garbled by text recognition).
- `0004_phase7.sql` run by the owner; the four study tables are listed in the Table Editor. Checked with the publishable key and no login: reading `study_settings`, `mastery`, `attempts`, `lesson_reads` and `questions`, and writing `mastery` and `attempts`, all give "permission denied". (`scripts.check_supabase run` needs the two test accounts, not set up yet.)
- `scripts.practice publish --write`: 114 questions written, 0 removed (39 past-paper, 38 with a hint; 75 generated, 40 quick). Read back with the secret key: 114 rows.
- Laptop flow on the published data: setup (exam in 17 days, 3 hours a day), the diagnostic (20 questions; Transpiration has none), the plan, a hint, a wrong numerical answer marked wrong, the prerequisite trace (one question on Hydrologic cycle, answered right), the gap saved as the focus. Three problems found and fixed: tasks split into pieces of 1 to 7 minutes at day ends (now never under 15 minutes, and the plan is made again with less time if that leaves minutes over); Transpiration planned with no lesson or questions (topics with neither are left out and named; topics without a lesson get practice time only); after the trace the page went back to the first topic (now back to the student's topic). The focus message said the plan "starts there" although the topic's prerequisite still comes first; the wording now says so.
- Deployed app (after the owner's push and reboot, 2026-12-03): the owner's login opened Practice; a wrong answer on a Hydrologic cycle question showed "Not right this time. Your mastery of this topic is now 0%." and the correct answer, with no error (a failed save would show one). No trace started, as the topic has no prerequisites.
- Deployed diagnostic (owner, 2026-12-03): setup saved, the 20-question diagnostic appeared, but **Finish the diagnostic** showed "The PrepPath database could not be reached". Cause: saving only `diagnostic_done` was an upsert, and Postgres checks the new row's NOT NULL columns (exam date, hours) before it finds the existing row, so it refused. The trace's focus save had the same fault. Our tests missed it because the test stand-ins did not enforce required columns. Fixed: a partial change is an update of the student's own row; the stand-ins and the laptop store now refuse a partial change without a setup row, like the database; a trace before setup names the gap and asks for the exam date. The answers and mastery saved before the failure stay; finishing again adds a second set of diagnostic answers.
- After the fix was pushed and the app rebooted (owner, 2026-12-03): **Finish the diagnostic** works on the deployed app. With the default exam date (tomorrow) and 2 hours, the plan keeps 4 topics (Hydrologic cycle, Forms of precipitation, Precipitation data analysis, Infiltration process; 30 minutes each, prerequisites first), names the 16 dropped and Transpiration as not planned; readiness 0%, 1 practice answer counted, progress table shown.
- Then the owner set the exam 9 days away: every topic fits, about 78 minutes each, foundations first, each day within the hours. Trace on the deployed app: a wrong answer on Forms of precipitation asked one question on Hydrologic cycle (answered right), named the gap ("The gap starts at Forms of precipitation and measurement"), stayed on that topic, and Today's plan showed the gap note. "I've studied this lesson" on Precipitation data analysis removed its Learn task from the plan (practice only, 33 min). Readiness rose to 1%, practice answers 2. Seen: a 31-minute task can be split over two days (16 + 15 min); the owner wants short tasks moved whole to the next day, later.
- Redone items (owner's go-ahead in chat, 2026-12-03: "correct what is wrong"): the 4 new questions and the new hint approved. The new Darcy's law question was corrected by hand rather than rejected: answer 130.35 → 13.03 m3/h per metre width (our calculator's result for its own expression; K = 1 cm/s, b = 24 m, gradient 3.4/225.4), unit and the solution's last two values to match; it then passed every check and was approved, with a note in its file saying it was corrected by hand. Now 80 of 80 generated questions and 39 of 39 hints approved; 79 of 80 questions pass every check (gumbel-g4 has no unit, correctly: a significance level). `scripts.practice publish --write`: 119 questions written, 0 removed.
- Added at the owner's request (2026-12-03): "Different hours today?" (today only, 0 for a day off; `0005_hours_today.sql`) and "Want to do more today?" (the next day's tasks with their buttons). Tested in laptop mode and logged in (556 tests pass); on the laptop's real data, 5 hours today gave 300 minutes of tasks today and the other days kept 3 hours. On the deployed app (0005 run, app rebooted, owner's account): with the usual 3 hours today had 180 minutes; saving 5 hours showed "Today: 5 hours, changed for today only (usually 3)" and 297 minutes of tasks (the rest stays free under the 15-minute minimum piece); saving 3.5 hours gave 204 of 210 minutes; "Want to do more today?" listed Fri 04 Dec's tasks. "Back to my usual 3 hours" removed the note and today went back to 180 minutes. The owner asked for short tasks to be moved whole to the next day later; not done.
- The laptop's secret key cannot read the four study tables ("permission denied for table study_settings"): 0004 grants them only to signed-in students. So student study data can be read only by the student through the app and by the owner in the Supabase dashboard, not by laptop scripts.

## Phase 9: admin page (2026-12-03)

- Plan approved by the owner on 2026-12-03 ("Approve the plan", chat) with the owner's choices: admin page in both places, the owner gives the second course, admin page first.
- Migration `0007_phase9_admin.sql`: an `admins` table with no grant to anyone (added only in the SQL editor), `is_admin()`, admins read every report and the error log and may change only `handled_at` and `handled_note` on reports, `admin_usage()` and `admin_students()` return totals and refuse non-admins. Tests check the grants and policies in the file (`tests/test_store.py`).
- Deployed app: the **Admin** page appears only when `is_admin()` is true (asked once per login, forgotten at logout; a failed check means no page). Reported answers (open, handled, all; mark handled with a note), monitoring (accounts, questions per day, errors by kind and the newest errors) and published content per course. Tested with Streamlit's test runner (`tests/test_admin_page.py`).
- `scripts.check_supabase` also checks that the test accounts are not admins and that a student cannot make themselves an admin, mark a report handled or read the totals (tested against stand-in databases).
- Laptop: `scripts/admin_app.py` puts the seven review pages under one sidebar; each was opened in the browser with the real CE 361 data, without errors.
- The privacy notice now says that admins read reports and errors and see totals.
- The owner ran `0007_phase9_admin.sql` in the Supabase SQL editor and added their own account as the one admin (`select count(*) from public.admins` = 1, owner's screenshot, 2026-12-03).
- Deployed check (owner's screenshots, 2026-12-03, after pushing 9a and rebooting): **Admin** appears in the owner's sidebar after logging in again. Reported answers: 0 open at first; the owner asked "what is phi index?" on Ask, reported the cited answer with the note "admin check"; the Admin page then showed 1 open with the question, the reply, its source (L9.pdf, page 3) and the note; after **Mark handled** it showed 0 open, 1 handled. Monitoring: 1 account, 6 questions in 14 days (2026-12-03: 1 student, 6 questions), no errors logged. Published content: CE361 with 21 topics, 20 lessons, 39 past-paper questions, 80 generated questions and 2 mock papers, matching what was published.

## Phase 9: one ingestion command (2026-12-03)

- `scripts.pipeline run --course X` runs fetch (Drive, checks, labels), review (stops until every downloaded file has a saved decision and at least one is approved), index and upload (a dry run unless `--permission-confirmed`). The state is saved before and after each step (`data/pipeline/<course>.json`), so a failure, a wait or a killed process resumes at that step; `--from` starts at a chosen step. Every problem, file by file, goes in `data/reports/<course>_pipeline.md`. Tested with stand-in steps and stand-in review files (`tests/test_course_pipeline.py`, 12 tests).
- Real run on CE 361, dry-run upload (2026-12-03): fetch 0 downloaded, 63 unchanged; review 63 reviewed, 61 approved; index 61 files, 712 pages (35 poorly read), 795 chunks, local index 0 added, 0 removed, 795 unchanged; whole run 17 s; exit code 0.
- Found by that run: the dry run allowed 45 files, but the cloud index holds 47. The two course handouts flagged only for printed email addresses were uploaded in Phase 4 with `--include-flagged` (the owner's decision), and a real upload removes cloud files that are not allowed. The command now takes `--include-scans` and `--include-flagged` like `scripts.upload_index`; rerun with `--from upload --include-flagged`: 47 allowed, 14 left out, matching the cloud. Nothing was uploaded: a real upload waits for the owner's yes.

## Phase 9: end-to-end test and CI (2026-12-03)

- `tests/test_end_to_end.py` runs the whole student flow in one session, twice: logged in with the stand-ins for Supabase (a new account by emailed code) and in laptop mode. Setup, diagnostic, first plan, the plan's task opening the lesson, lesson marked studied, a cited answer on Ask, a wrong practice answer and the trace finding the gap, a right answer raising mastery, the revised plan giving the gap more time, a mock endsem part by part with self-marking (9 of 9), mastery raised by the results and readiness changed on the plan. Both pass (about 2 s each).
- `.github/workflows/tests.yml` runs every test on each push and pull request on Python 3.13: no secrets, read-only repository access, actions pinned to commits (checkout v7.0.1, setup-python v7.1.0, the latest releases on 2026-12-03). It installs `requirements-ci.txt`: the app, pytest and the laptop libraries the tests import, without Docling's models or RapidOCR (the tests use Docling's document types and fake OCR). `tests/test_ci.py` checks the workflow and that the CI versions match the laptop's.
- Run as CI would, on the laptop: a fresh clone (no `data/`, no `.env`) and a new Python 3.13 environment from `requirements-ci.txt` only: **644 passed** in 5 min (slowest test 2.3 s). The first such run took 40 min (639 passed, before `test_ci.py`); per-file and repeated runs did not reproduce the slowness. One run of the end-to-end file alone failed once after 220 s during that time; its message was not kept, and 5 later runs and the full run passed. To watch on GitHub.
- First run on GitHub (commit 5fc4f6b, 2026-12-03, Ubuntu, 1 min 25 s): **637 passed, 7 failed**. All 7 failures were the laptop chunk viewer (`scripts/chunks_app.py`): its "Open the copy on this laptop" button used `os.startfile`, which exists only on Windows, so the page could not even be drawn on Linux or macOS. A real portability bug the Windows laptop never showed. Fixed: `page_tools.open_file` uses the Windows file association, `open` on macOS and `xdg-open` on Linux (`tests/test_page_tools.py`). The rerun on GitHub after the owner pushes the fix is recorded below.
- The slow first run on the laptop did not happen on GitHub: the whole suite took 41 s there.

## Phase 9: monitoring and backup (2026-12-03)

- Plan choice by the owner (2026-12-03, chat): backups with `pg_dump` (PostgreSQL's command line tools), not the Supabase CLI (needs Docker) and not the laptop key (would leave out logins and study data). Supabase's backup page says free projects get no daily backups and should export their data themselves.
- Monitoring: migration `0008_phase9_monitoring.sql` adds answers, model calls and search and answer milliseconds to each student's day in `usage`, through `record_answer()` (only the caller's own row for today, numbers capped as in `config.MONITOR_MAX_MS` / `MONITOR_MAX_CALLS`; never the question). Ask counts the Gemini calls of each answer (a follow-up question makes two: the rewritten search and the answer) and times the search and the writing; a failure to record never breaks the chat. **Admin → Monitoring** shows model calls for 14 days and the average search and answer times, overall (weighted by answers) and per day. Tested with stand-ins (`tests/test_app.py`, `tests/test_admin_page.py`, `tests/test_store.py`); `scripts.check_supabase` checks that a visitor cannot record an answer.
- Backup: `scripts.backup run` saves the data of every `public` table and of `auth.users` and `auth.identities` with `pg_dump --data-only` (the tables come from our migrations); `restore` runs the migrations into an empty copy project, loads the data with `session_replication_role = replica` and compares row counts; it refuses the live project and asks for the copy's project ref to be typed. The database password reaches the tools only through `PGPASSWORD` and is masked in error messages. Tested with stand-ins for pg_dump and psql (`tests/test_backup.py`). First real backup (2026-12-03, PostgreSQL 19.0 command line tools, Session pooler connection string in `.env`): 16 tables in 362 KB, matching what is published and used: 1 login (`auth.users`, `auth.identities`), 1 admin, 1 student, 21 topics, 20 lessons, 119 questions, 2 mock papers, 2 mock attempts, 63 answer attempts, 21 mastery rows, 1 lesson marked studied, 1 report, 1 usage day, 0 errors. Saved under `data/backups/` (ignored by Git). **Restore test** (2026-12-03, run by the owner): into a new, empty free project made only for this (same region), the copy's project ref typed at the prompt; migrations 0001 to 0008 ran without error, the data loaded, and all 16 tables have the same rows as the backup (for example 119 of 119 questions, 63 of 63 attempts, 1 of 1 login). The backup can be restored.
- Bug found while testing monitoring, **affecting the deployed app**: a second reply in the same Ask session crashed the page ("multiple elements with the same key='report_5'"). Each reply's report form was named after the last source number instead of the reply, because the sources loop reused the variable. Reproduced in a real browser on the laptop (the real app with the test stand-ins for Supabase), fixed, and checked again in the browser: three questions in a row, three replies, three report buttons, no error. A test asks two questions and reports the first reply (`tests/test_app.py`). The single-question tests had never shown it.
- GitHub Actions on the 9d commit (f7590d0, 2026-12-03): **668 passed** in 39 s; the Linux failure is gone.
- Deployed check (owner's screenshot, 2026-12-03, after pushing 9d, running 0008 and rebooting): two questions in one Ask session, "what is phi index" style then "What is a class A pan?": both cited answers on screen (L9.pdf page 3; L5.pdf page 8), each with its own **Report a problem** button, no error.
- Deployed **Admin → Monitoring** right after (owner's screenshot, 2026-12-03): 1 account, 8 questions in 14 days, 0 errors; **3 model calls** for the **2 answers** counted since 0008 (the first question one call; the second a follow-up, so two: the rewritten search and the answer), average search time 1.8 s, average answer time 2.9 s. Today's row: 1 student, 8 questions, 2 answers, 3 model calls, 1.8 s, 2.9 s (the 6 earlier questions came before 0008, so they have no times).

## Phase 9: second course, CE 351 Foundation Design (2026-12-03)

- Two Drive folders (2024-25 and 2025-26 offerings) given by the owner; the link is only in `data/courses.local.json`. The course name was read from the 2025-26 handout. `scripts.pipeline run --course CE351`: 95 files downloaded, 0 failed; 1 exact duplicate, 5 near-duplicate pairs, 17 scans, 2 unreadable (`.xlsx`, `.sdocx`).
- Review (owner's decisions in chat, saved by Claude through the review code, each with a note): 53 approved, 42 kept out. Kept out: 5 books and the Som & Das problems; L16 a and L16 b (scanned Bowles pages); 9 IS codes; all lab material (owner: not needed); student lab reports, the group list and the group project; the term project sheets; self notes and the two 340-page notes (writer unknown); `.docx` copies. The owner asked to keep `L37, 38 and 39` (scanned Craig textbook pages that read well), the Quiz 1 solutions and the midsem paper with its solution key.
- Mistake found while saving decisions: a script of Claude's kept the review file open for reading while saving, so Windows refused the save twice ("If it is open in Excel..."). The review code was not at fault; the script now reads the file into memory first.
- First index: 51 files, 589 pages (27 poorly read), 648 chunks, about 50 minutes (Docling and OCR on slide images). OCR of typed slide text was good; handwriting on the Quiz 1 solutions and the midsem solution key came out garbled (for example "5.4�cra = 5.4�1.5�1.5").
- New: typed transcripts (`preppath/index/transcript.py`, checking page `scripts/transcripts_app.py`, 18 tests). Claude read and typed 19 pages: the midsem 2024 solution key (pages 2-14; it is the official "Solution Key of Midsemester Examination 2024-25", not a student's notes; one transcriber's note on a stray "375.93"), the Quiz 1 solutions (3 pages) and the two Quiz 2 photos (question paper and the SPT N / bearing capacity chart). The owner said in chat that they were checked; the page's button had not been pressed, so they were marked checked on that word. Midsem and quiz files labelled 2024 from their headers.
- Second index: 53 files, 591 pages (27 poorly read, none of them typed), 651 chunks (19 added, 16 removed). Cloud upload with `--include-flagged --include-scans --permission-confirmed`: **651 chunks from 53 files** in Qdrant Cloud, 0 removed. Full test suite: 683 passed.
- Topics: the first Gemini draft wrote lecture keys with the file name after them ("F5 L2, L3.pdf"), so our check dropped every lecture link. Fixed (`preppath/topics/draft.py`, a key followed by its file name now counts; test added) and drafted again: 25 topics in 8 units, no loops. At the owner's request Claude added "Eccentrically Loaded Foundations" (Quiz 2's question 2 is on it) and linked L14, L31 and L37-39, the only unlinked files. The owner accepted all 26 in chat ("Reviewed, all okay"); the review page's ticks had not been saved, so they were marked reviewed on that word.
- Tags: 585 of 651 chunks tagged (every topic at least 10 chunks), set locally and in Qdrant Cloud. The run took 24 minutes, not 10 to 15: the laptop was on battery at 15% (processor at about 70%) with 1.7 GB of memory free.
- Past papers: paper splitting now uses checked transcripts (`preppath/topics/papers.py`, test added), so the scanned midsem and the quiz photos could be split. Gemini: 17 questions from 5 files. Corrected by Claude, accepted by the owner: midsem 3(a) marks 1.5 + 4.5 changed to the paper's [3+6]; the 3 questions of the separate Quiz 1 solutions file merged into the paper's questions as their solutions (they were counted twice); the Quiz 2 chart gave none. **14 questions from 3 papers, 80 marks** (midsem 45 plus a 5-mark bonus, two quizzes of 15). No endsem paper, so post-midsem topics have few PYQ marks; with 3 papers the weights lean on the equal share (`PYQ_BLEND_PAPERS` = 4).
- Coverage: **26 covered**, 0 partial, 0 missing. Published to Supabase: 26 topics and 14 questions, 0 removed (only CE 351 rows are touched).
- Lessons: 26 detailed lessons by Gemini (one call each; four 503 waits; the last two written on a second run). Our checks: 21 of 26 pass. The 5 with notes were looked at by Claude: the flagged numbers are Terzaghi's standard coefficients (1.3, 0.4, 0.3, 0.5) and the ½ in Pa = ½γH²Ka, which the slides show only as equation images; one note says Boussinesq is not in the "stresses due to applied loads" pages (it is its own topic). The Terzaghi lesson's solved example is the midsem 2024 plate load question, from the typed solution key. The owner wrote "Reviewed, publish them"; no decision had been saved on the review page, so all 26 were approved on that word. Published: 26 lessons written to Supabase, 0 removed.
- Practice: 104 generated questions (26 topics x 4: 2 quick multiple-choice, 2 practice) and 14 past-paper hints by Gemini (503 waits at first; the hint writer never sees the answer keys). Our checks flagged 15 questions. Corrected by Claude, 13: units set to dimensionless or blows per 30 cm (6), pi instead of 3.14159 (3), the formula or unit conversion written into the question (3, including the plate load formula S_f = S_p [B_f(B_p + 0.3) / (B_p(B_f + 0.3))]^2), and two wrong answers recomputed (immediate settlement 0.0393 m, not 0.04368; plate load 20.45 mm, not 36.45); also "0.3 m diameter" of a square pile to "0.3 m side" and a stress in kN/m3 to kN/m2. Rejected, 2: a "minimum L/d" question that only divides two given numbers, and an N1(70) question whose answer was the uncorrected N. Result: 102 of 104 pass every check, 14 of 14 hints pass.
- The owner wrote "Reviewed, publish them"; again no decision had been saved on the review page, so the 102 questions and 14 hints were approved on that word (noted on each). `scripts.practice publish --course CE351 --write`: **116 questions written** (14 past-paper questions with hints, 102 generated, 52 quick ones for the diagnostic), 0 removed (only CE 351 rows are touched).
- Mock paper: `scripts.mock blueprint` found 1 reviewed midsem (2024) and no endsem paper, so only a mock midsem can be made: 45 marks, 120 min, 7 questions following midsem 2024, with the few-papers warning. The draft scope put all 26 topics in the midsem; the owner chose to leave out the 5 pile topics ("Leave out piles", chat), which both offerings teach after the midsem and midsem 2024 did not test. Scope accepted on that word.
- Generation (Gemini writes, a second call solves without the answers): 4 of 7 questions copied the past papers in the passages (the midsem 2024 ring footing without the ring, the midsem 2024 water table question, the Quiz 1 wall twice). Redone with a note not to copy; the rewrites were new but three still contradicted their own expressions. Corrected by Claude, each recomputed by `calc.py`: p-1 2V:1H circle 53.05 / 19.10 / 9.74 kPa (stated 132.63, 24.36); p-3 a 20 kPa surcharge added, 0.3333, 40.66 kPa, 141.99 kN/m; p-5 Terzaghi circular footing 618.3 kPa (stated 595.65); p-6 crack depth 1.925 m and thrust 208.9 kN/m with gamma_w = 10 stated (stated 182.44, its expression gave 220); p-7 primary consolidation 143.8 mm (stated 128.89), and its secondary consolidation part replaced by a second load case (240.1 mm) because the formula is not in the course material; p-2 the formula and "cohesionless, at the surface" written into the text (675 kPa).
- The independent solver was run again on the corrected questions and disagrees on every numerical one; each was checked by hand and the solver is wrong (for example 2.31 m for a crack depth of 20 / (18 x 0.577) = 1.925 m). Remaining notes are formula constants (180 for degrees, the triangle's 0.5) and Ka without a unit. Lesson: where typed solution keys are among the passages, the writer copies past papers; only reading catches it.
- The owner wrote "Reviewed, publish it"; no decision had been saved on the review page, so all 7 were approved on that word (noted on each). `scripts.mock publish --course CE351 --write`: 1 mock paper written, 0 removed.
- Deployed check (owner's screenshots, 2026-12-04, after pushing f2a6cc8 and rebooting), logged in, course CE351: setup (exam date 2026-12-11, 3 hours a day); the diagnostic with one quick question on each of the 26 topics and "Not studied yet"; Today's plan (readiness 0%, 7 days to the exam, the time-is-short warning, Learn and Practise tasks with Open lesson buttons, coming days, progress for all 26 topics); a practice question with its source link (L1, page 6), hint and next step, answered wrong on purpose ("Not right this time", the answer shown); Practice → A mock paper listing Mock midsem 1 (45 marks, 2 h, 2% rule, follows midsem 2024, the one-paper warning); the paper started ("Time left for the paper: 1:59:50"), answers entered, handed in, the theory question self-marked "Partly", results 1.5 of 45 by topic weakest first (Ultimate and allowable 1.5 of 3, 50%) and the mastery update message. Not seen in these screenshots: an opened CE 351 lesson. The owner's diagnostic and mock answers are the owner's test data.

## Phase 9: evaluation questions (2026-12-04)

- Question files: CE 361 has 50 retrieval and 50 answer questions (drafted earlier); CE 351 has 20 retrieval and 20 answer questions (10 answerable, 10 not in the material), drafted by Claude on 2026-12-04, with every cited page checked by code for the words of its answer.
- Check: the owner checked one CE 351 question on the checking page (`scripts/eval_check_app.py`); the decision saved to the file at once. The owner then said in chat "all 140", and Claude marked the other 139 correct with the note "owner approved all in chat on 2026-12-04 without reading each one". So the questions are drafted by Claude and not read one by one by the owner: the evaluation report says this.
- Chat evaluation run again (2026-12-04, `scripts.evaluate_chat run`), report half, hybrid+rerank: CE 361 recall@5 100%, refusal accuracy 96% (threshold 0.885, unchanged; mistake: Muskingum-Cunge answered by the score). CE 351 recall@5 93%; refusal accuracy 85% at the app's threshold 0.885 (rock mass rating and the lab report request pass the score). A threshold tuned on CE 351's own tune half (7 questions) gave -2.147 and 54%: too few questions to tune on, so the app keeps 0.885. The report now shows both.
- PrepPath against plain Gemini (`scripts.evaluate_chat compare`, same model, gemini-3.5-flash-lite): refusal accuracy CE 361 100% against 62% (Gemini answered 10 of 14 questions the material does not cover), CE 351 100% against 54% (6 of 7). PrepPath cited a right page on every answered question. Key points covered (word check): CE 361 64% against 36%, CE 351 79% against 65%. Blind sheets: 10 pairs (CE 361) and 6 (CE 351, only 6 answerable questions in its report half); no giveaway words found, but answer length may hint at the writer.
- Review pages saving (checked 2026-12-04): on the running admin app, "Save and next" on the Lessons page (an approved CE 351 lesson saved again as approved) rewrote the file at once, byte for byte the same, and moved to the next topic; the evaluation page saved the owner's first question check at once. Every review page has a test pressing its save button. No saving bug was found: the owner's earlier approvals were given in chat, not with the page buttons.
- Embedding comparison again (2026-12-04, `scripts.compare_models run`, recall@10 and MRR without the reranker). CE 361, 50 approved questions: every figure the same as the Phase 2 run; current hybrid (bge-small + BM25) 100%, MRR 0.885, the best of the hybrids. CE 351, 20 questions (first run; Splade, nomic and minicoil skipped with the new `--skip` option, the slowest and no better on CE 361): current hybrid 95%, MRR 0.767; granite + BM25 100%, MRR 0.843 (one question more, worth 5 points), but it is worse on CE 361 (0.873) and needs about 4.8 to 7 GB of memory while indexing, against 1.2 to 1.5 GB. Current models kept; the deployed chat adds the reranker on top (CE 351 recall@5 93%).
- Grades (2026-12-04): the owner did not grade the 16 blind pairs one by one; the owner's words: "yeah i mean the answers are fine, the detailed ones are right. all are faithful". The CE 351 faithfulness answers are marked faithful (6 of 6) on those words; no blind score is reported. Report: `docs/evaluation.md`.

## Phase 8 approval (2026-12-03)

- The owner approved Phase 8 on 2026-12-03 ("i have rebooted the app, and approve phase 8", chat), after the deployed midsem and endsem checks below and the reboot with the unit-label change (c6960ad). The three understanding questions were left unanswered. Carried forward: the two-account check (now also covering mock attempts) before students are invited; more mock papers when the owner wants them.

## Phase 8: mock papers, first run (2026-12-03)

- Blueprint from the reviewed paper headers: midsem 45 marks in 120 min (17 questions, following midsem 2025; "tick the correct option(s)", so objective questions may have several correct options); endsem Part I 20 marks in 60 min with negative marking on TRUE/FALSE (15 questions, following endsem 2025 Part I), then Part II 70 marks in 120 min (10 numericals, following endsem 2023 Part II, whose file holds only 20 of its 70 marks, so the pattern repeats). Warning on both: 1 midsem paper, 2 endsem papers (under `MOCK_MIN_PAPERS` = 3). Transpiration has no material and is left out. Scope drafted from the papers (the endsem papers tested only post-midsem topics); accepted by the owner in chat ("Accept as drafted").
- Generation: one Gemini call per topic to write, one per topic to solve without the answers (`gemini-3.5-flash-lite`, about 40 calls). The first endsem run stopped on the free per-minute limit (429); a busy reply had also made the script repeat the calls that had worked. Fixed: each call is tried again on its own after a wait (`MOCK_RETRY_WAITS`); the endsem then ran through.
- Our checks plus the independent solve: midsem 13 of 17 questions pass and agree; endsem 12 of 25. Found: 6 endsem numericals whose stated answers contradict their own calculation (for example 0.011 where the expression gives 108.9); a midsem convolution set up wrongly (2-hour pulses lagged by 1 hour; both the stated answers and the solver's are wrong); an objective question with every option correct; an ambiguous S-hydrograph question (the solver disagrees on one option); several answers without a unit (some correctly dimensionless: porosity, risk, frequency factor). Two wordings of our own notes were fixed (a doubled "the calculation:" and pi written as 3.14159 counted as an unknown number).
- Redo before the owner's review ("Yes, redo them first", chat): Gemini rewrote the 9 clearly wrong questions (midsem p-5, p-15; endsem i-11, i-15, ii-1, ii-2, ii-5, ii-6, ii-7). Four were still wrong and were corrected by hand to our own arithmetic, each now recomputed by `calc.py`: midsem p-15 (ordinate interval added; Q4 = 210, peak 310 m3/s at 5 h), endsem ii-5 (travel time 423 s, not 33 s: the gradient was left out), ii-6 (evaporation 4949200 m3, not 4909600), ii-7 (flow per width 0.0096 m2/s, not 0.096; specific discharge 0.000759 m/s).
- Endsem ii-1 (Modified Puls) passed every check but mixed up two storage forms. At the owner's request ("Redo ii-1 first") Gemini rewrote it; the new version still contradicted itself (dt 3600 s and 1800 s, a right-hand side computed and then replaced), so it was written by hand: one routing step with 2S/dt + Q from the trapezoidal rule in the cited passages, table interpolation, and the new storage (6389.73 m3/s, 20.96 m3/s, 5731896 m3). The independent solver answered with the slide example's numbers instead of the question's.
- After these: midsem 15 of 17 and endsem 13 of 25 questions without notes. Every remaining note was checked by hand: the solver is wrong (i-15, ii-1, ii-5 part 1, ii-6, ii-9, p-11), a unit-free answer, a formula constant (1.2825 = pi/sqrt(6), the 2 in Dupuit's formula), or a key for the owner to judge (i-3, p-8).
- The owner approved all 42 questions in chat ("all approved, settle the notes you want", 2026-12-03); recorded on each question. The keys left to the owner were checked against their cited passages: endsem i-3 is FALSE ("Prefer hydrologic year (June to May in India ...) over calendar year"); midsem p-8's option D is the lecture's own sentence (S-hydrograph by superposition of unit hydrograph ordinates multiplied by D). Endsem ii-4 gives the same 100-year flood either way (frequency factor, or 2785.35 + 453.74 x 4.6001). Midsem p-15's 1-hour ordinate spacing matches the lecture's worked example of the same hydrograph. The remaining notes stay in the files as a record; none is a wrong answer. `scripts.mock publish` (dry run): both papers ready.
- The owner ran `0006_phase8.sql` in the Supabase SQL editor ("Ran it, publish", chat). `scripts.mock publish --course CE361 --write`: 2 mock papers written, 0 removed. Checked on the real project: a visitor who is not logged in is refused on `mock_papers` and `mock_attempts` (read and insert, 42501); the laptop's secret key reads both papers (midsem 45 marks, 120 min, 17 questions; endsem 90 marks, 180 min, 25 questions) and is refused on `mock_attempts`. Not run: `scripts.check_supabase` (needs the two test accounts, the deferred two-account check).
- Deployed check (owner's screenshots, 2026-12-03, after pushing 823b1f6 and rebooting): Practice → A mock paper lists both papers with marks, time, parts, rules, the papers they follow and the few-papers warning; the start button waits for the time checkbox; the midsem started with "Time left for the paper: 1:59:51 (ends at 19:38)"; answers were entered; after handing in, the written answer was self-marked, then the results showed 1 of 45 marks, each topic weakest first with its score and mastery before, the mastery update message and every question's solution.
- Found in the deployed check: midsem question 16 (precipitation data analysis, 10 marks) had passed every check and been approved, but was confused (the formula given inside part 1 with two readings, part 2 about 6.25 gauges against the 25.51 of the rest, 19.51 additional gauges). Rewritten by hand from the lecture example (mean 918.6 mm, 25.51 gauges): Cv = 100 x 464 / 918.6 = 50.51%, N = (50.51/10)^2 = 25.51, 26 - 6 = 20 more gauges; the independent solver agrees on all three. Lesson: the checks catch wrong numbers, not confused wording; only the owner's reading does. The owner's test attempt on their own account changed their mastery (it is the owner's test data).
- The owner approved the rewritten question 16 ("Approve and republish", chat); `scripts.mock publish --write` wrote both papers again, and Supabase now holds the new question 16 (answers 50.51, 25.51, 20).
- Deployed endsem check (owner's screenshots, 2026-12-03): Part I question 1 answered right and question 2 wrong on purpose, then "I have finished this part" and Finish Part I; after handing in, the results showed Part I 0 of 20, Part II 0 of 70, "Negative marking took away 0.5 marks", Gumbel's distributions -0.5 of 10.5 with a score of 0% (a topic score is never below 0) and Rational method 0.5 of 5.5 (9%). Seen there: a unit-free part read "answer in no unit"; it now reads "a number without a unit" (laptop tests; on the deployed app after the next push).

## Phase 7 approval (2026-12-03)

- The owner approved Phase 7 on 2026-12-03 ("Approve Phase 7", chat), after the deployed checks above. The owner left the three understanding questions unanswered for now. Left for later at the owner's request: short tasks moved whole to the next day; the two-account check before students are invited.

## Phase 6 approval (2026-12-03)

- The owner approved Phase 6 on 2026-12-03 ("Approve Phase 6", chat), after the deployed check and the faithfulness grades above. Shorter and simpler lesson versions are left for later.
