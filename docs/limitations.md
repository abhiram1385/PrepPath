# Known limitations

What PrepPath does not do, or does only partly, as of 2026-12-05. Each guide has its own limits section with more detail; this page brings them together. Items marked **open** are known and not yet fixed.

## Reading the course material

- **Handwriting is read badly.** Text recognition (RapidOCR) gets words and some numbers, and often misreads equations and symbols. Those pages are flagged, and answers link to the page image. Typed transcripts fix a page, but somebody has to type them. CE 351's Earth Pressure Theory lectures (Parts 1–4) have none, so Ask answers about earth pressure from poor text (**open**, left by the owner).
- **Equations in typed PDFs are not read as text.** Docling's formula reading took over 10 minutes a page on the laptop, so it is off. An answer about a formula may cite the right page without quoting the formula; the student opens the page.
- **Pictures and diagrams are not described.** They can only be reached through their page.
- **Text faults (open):** the "ff" ligature comes out as "!" ("Runo!", "E!ective"), and tables inside past-paper questions show as rows of `|`.
- **Some fonts cannot be decoded** (shown as `�`, or μ as `=`). Such pages are flagged `garbled`.
- **Privacy checks miss things.** Names without a label such as "Name:", handwriting and pictures are not detected. The owner's review is the real check.
- **Only approved files count.** Scanned or handwritten files and privacy-flagged files reach the cloud only when the owner includes them, so the deployed app can know less than the laptop.

## Ask (the doubt chat)

- **General answers are not checked.** When the material does not cover a question, Gemini answers from its own knowledge under the label "Not from your course material". It may be wrong, or differ from how the instructor teaches it. Nothing checks it but the student.
- **The model decides what kind of reply to give.** Cited answer, general answer or decline: Gemini chooses, following its instructions. It may use a loosely related page too freely, or decline a borderline question.
- **A citation proves the page was given, not that it says the claim.** Our code removes citations to pages the model was not given. Whether a cited page really supports a sentence was checked only by the owner's grades: 12 of 12 (CE 361) and 6 of 6 (CE 351).
- **Follow-ups see only the last answer.** The rewrite reads the last 4 messages; the answer itself gets the previous answer and its pages, not older answers.
- **Agentic Ask did not make answers more often right, and costs twice the calls.** On the 89 practice numericals it got the same number right as Ask without tools (88 of 89, against the corrected answers), with about 1.9 Gemini calls per answer instead of 1 ([evaluation.md](evaluation.md) section 7). The gain is exact arithmetic, a second search and past-paper lookups when a question needs them. The tools are not perfect either: the model sometimes types a calculation wrongly into the calculator (seen once, harmless there), asks for one tool per turn so a long calculation uses up the 3 turns, and its working in the text can still contain a slip that the tool result does not fix. `AGENT_ENABLED = False` switches it off.
- **The free Gemini limit is shared by every student.** One key and the free tier: when the daily limit is used up, Ask and every Gemini step on the laptop stop until midnight Pacific time (13:30 India time). With many students it will run out, and agentic Ask (about two calls per answer) makes it run out about twice as fast. Admin → Monitoring shows the model calls per day.
- **What students type goes to Google.** The free tier may use inputs to improve Google's products. The privacy notice tells students; nothing else stops a student typing private details.
- **A reopened chat keeps the page text of its last answer only.** Older answers keep their sources (file, page, Drive link); a reply that was only a page list (AI answers off) comes back without its excerpts. Saved chats stay until the student deletes them: there is no automatic clean-up.
- **Ask lists courses when the app starts.** A newly uploaded course appears in Ask after the app is rebooted.

## Generated content (topics, lessons, questions, mock papers)

- **The checks catch invented numbers, wrong arithmetic, bad citations and give-away hints.** They cannot tell whether a question is well posed, whether a lesson left out the central idea, or whether a self-consistent answer uses the wrong formula. Two models can agree on a wrong answer. Only the owner's reading catches these.
- **Many approvals were given in chat, not item by item.** For example "Reviewed, all okay" or "Reviewed, publish them": the owner reviewed but did not press each page button, and the decisions were applied from those words ([evidence.md](evidence.md)).
- **Where solution keys are among the passages, the writer copies past papers.** CE 351's first mock questions did; they were redone and corrected by hand.
- **Lessons come in one version (open).** The shorter and simpler versions in the plan are not written.
- **Transpiration (CE 361) has no lesson or questions:** the material has too little on it.

## Study plan, practice and mock papers

- **PYQ weights rest on a few papers:** CE 361 has 4 past papers with marks, CE 351 has 3. They are blended toward an equal share, and the app says so. Past papers show what was asked, not what will be.
- **The diagnostic is rough:** one question per topic gives 0 or 1. Practice corrects it.
- **Self-marking trusts the student,** and a student can change their own rows. Either only changes their own plan.
- **Short tasks are moved whole to the next day** instead of split (**open**, owner: later).
- **CE 351 has no mock endsem,** because there is no endsem paper in the material.
- **Mock answers can be read early** through the database API. This only harms the student's own practice.
- **Written mock answers are not stored** (only the self-mark). They are lost if the page is closed before marking.

## Evaluation

- **Three published practice answers are wrong** (found by the numericals check, 2026-12-05; left as they are by the owner's decision, 2026-12-06): CE 361 `steady-flow-to-a-well-g4` (503.75 m², published 504.75), CE 351 `mat-and-raft-foundations-g4` (75 mm in the course's IS 1904 table, published 100 mm) and CE 351 `stresses-due-to-applied-loads-g3` (1.65 kPa for the question as written, published 59.5 kPa).
- **Claude wrote all the evaluation questions** (140) and the student-style conversations (41 turns). The owner approved the questions without reading each one. Questions from real students would be a harder and fairer test.
- **Small numbers:** one question is worth 3.8 points of refusal accuracy on CE 361 and 7.7 on CE 351.
- **No blind grades:** the owner gave an overall judgement instead of grading the 16 pairs one by one.
- **The 9f refusal figures were measured before the Ask overhaul** of 2026-12-04, under the old policy.
- **The student-style test sets are small and were drafted by Claude:** 23 turns for CE 361 and 18 for CE 351 (both "after" runs: every turn as expected). Real students' questions (9g) are the fairer test.
- **Hardly tested by students.** Instead of the 5–10 students in the plan (the spec asked for 5), two of the owner's friends used the deployed app and found it useful (owner's report, 2026-12-05). That was informal: no before/after quiz and no notes on where they got stuck, so how new students find it, and how Ask handles questions in their own words, is not measured.

## Running it

- **Free plans everywhere.** Streamlit Community Cloud has little memory (the app restarts if the search models outgrow it). Supabase's free plan has no downloadable backups (`scripts.backup` does it by hand) and pauses inactive projects. Qdrant Cloud's free cluster is small.
- **Attempt limits live in the app's memory:** 5 wrong passwords or codes in 15 minutes, 3 code emails an hour. They reset when the app restarts.
- **One laptop holds everything else:** the local index, the reviews, the transcripts and the backups are in `data/`, which is never committed. Back up the laptop's `data/` folder separately.
- **The local index opens in one program at a time.** Close the chat or admin app before indexing or evaluating.
- **The keys are not rotated** (owner's decision, 2026-12-04). They have been kept only in `.env` on the owner's laptop and in the Streamlit secrets, and never committed. If any of them is ever shared or leaked, rotate that one (Gemini, Supabase, Qdrant Cloud, Gmail app password) and update both places. (The two-account check passed on 2026-12-04: 49 of 49 database checks and the manual two-browser check.)

## Error alerts

- **An alert needs the database** (Phase 11): errors are counted in Supabase, so if Supabase itself is down nothing is logged or counted and no email goes out. If the whole app is down, nothing runs to send one either; Streamlit's own emails or an outside uptime check would cover that.
- **Students can add rows to the error log** (they have always been allowed to, so the app can log errors in their session). A student who did so on purpose could set off up to 6 alert emails a day, or use up one kind's cooldown; they still cannot read the log or the alerts.
- **An email waits for Gmail.** The alert is sent inside the request that met the fifth error, so that one page can take up to 10 more seconds; it happens at most 6 times a day.
- **Gmail app passwords** are "not recommended" by Google but still supported for accounts with 2-Step Verification; Google revokes them when the account password changes. Then the alerts fail (shown as "email failed" on the Admin page) until a new one is set.

## Guest account

- **One shared account for visitors** (2026-12-06): every guest shares the daily cap of 30 questions, the study plan, practice results and mock attempts. Each browser's saved chats are kept apart by PrepPath's code (a random key the browser keeps and sends), not by the database, since all guests are one account; clearing the site's data or changing browser loses the list.
- **The guest password is public.** Our app gives guests no way to change it, but anyone who also had the Supabase project address and publishable key (kept in the Streamlit secrets, not public) could change it through Supabase directly; then reset it in the dashboard and in `GUEST_PASSWORD`.
- **The guest account opens the course material to people outside IITK.** The material was used on the basis of educational, IITK-only use (see Permissions); the owner chose to add the guest login on 2026-12-06 after this was pointed out.

## Permissions

- **No written permission from the instructors.** The owner decided on 2026-12-02 not to wait for it (educational, IITK-only use, verbal agreement reported), and reported the CE 351 instructor's agreement ([evidence.md](evidence.md), "Permissions").
- **Handwritten notes by other writers** stay out of the cloud until their writers agree.
- **The public README shows the walkthrough** (2026-12-06): twelve screens with short excerpts of AI-generated lessons, questions and answers made from the instructors' material, in `docs/walkthrough/`. The owner chose to publish them so recruiters can see the app. The course files themselves are not in the repository.
