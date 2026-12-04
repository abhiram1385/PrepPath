# Student test (Phase 9g)

Owner's decision (2026-12-04): one friend will test the app later, not 5–10 students. The same session script works for one person; report it as one person's use, not as a study.

**Result (2026-12-05):** two of the owner's friends used the deployed app and found it useful (owner's report). The kit below was not used: no quiz, results sheet or notes on where they got stuck. The owner closed 9g with this.

5–10 IIT Kanpur students use the deployed app (`preppath-iitk.streamlit.app`) while the owner watches, with a short quiz before and after. The plan (`docs/plan.md`, 9g): note where they get stuck, fix the main problems, and report the quiz comparison **as early evidence only** (few students, one short session, no control group).

## Before inviting anyone

- [ ] The two-account check passed (done, 2026-12-04, `docs/evidence.md`).
- Key rotation: not done, by the owner's decision (2026-12-04); see `docs/limitations.md`.
- [ ] Remove the `TEST_USER_*` lines from `.env`; the two friends change the passwords they set for the check.
- [ ] Gemini's free limits are per project and per day (they reset at 13:30 IST). Each Ask message uses up to 2 model calls, and a student may send up to `DAILY_MESSAGE_CAP` (30) a day. Check the requests-per-day limit of `gemini-3.5-flash-lite` in AI Studio, and spread sessions over the day or over two days rather than ten students at once.
- [ ] Open the app once on the day (Streamlit Community Cloud sleeps when idle; the first visit wakes it).
- [ ] Students sign up themselves with their own IITK address. Never type a student's password for them.

## What to tell students (read out or send)

> PrepPath is a study assistant for CE 361 (and CE 351) made from the course material. This is a test of the app, not of you. It takes about an hour. Your account stores your exam dates, study hours, practice answers and mock results, and other students cannot see them; the project owner can see them in the database, and uses only totals and error reports. Questions you type in Ask, with pages of the course material, are sent to Google's Gemini to write the answer, and on the free tier Google may use them to improve its products, so don't type personal details there. Your quiz scores and comments are reported without your name (S1, S2…). You can stop at any time and ask for your account to be deleted.

## The session (about 60 minutes)

| Step | Time | What the student does | What the owner notes |
|---|---|---|---|
| 1. Quiz before | 5 min | Form A or B (below) on paper, without the app or notes | Score out of 6 |
| 2. Sign up and setup | 5 min | Sign up, pick the course, set exam dates and study hours | Anything unclear in sign-up or the code email |
| 3. Diagnostic | 10 min | Take the diagnostic | Questions they found confusing or wrong |
| 4. Today's plan and Learn | 10 min | Open today's plan, study one lesson it suggests, mark it studied | Do they understand why the plan picked it? |
| 5. Practice | 10 min | Answer 5 practice questions, use a hint on at least one | Hints useful? Answers marked fairly? |
| 6. Ask | 10 min | Ask 3 doubts of their own, in their own words, with at least one follow-up ("give an example of that") | Kind of reply (cited / general / declined), wrong or unhelpful answers, errors |
| 7. Quiz after | 5 min | The other form | Score out of 6 |
| 8. Feedback | 5 min | The questions below | Their words |

A mock paper (Practice → A mock paper) is optional: it takes as long as the exam. Students who want to can try it later, on their own, and report back.

Half the students take **Form A before and Form B after**, the other half the reverse (S1 A→B, S2 B→A, S3 A→B…), so a difference between the forms does not look like learning.

## Quiz (CE 361)

Two forms of 6 objective questions each, in `data/student_test/CE361_quiz.md` with the answer keys. It is kept in git-ignored `data/` because the questions come from the course material. They are twelve questions the owner approved for Practice (`data/practice/CE361_published.json`), one per topic, with the options reordered. **Students may meet these same questions in Practice during the session**; that is part of why the comparison is early evidence only. Write the score out of 6.

For CE 351 students, pick twelve objective questions the same way from `data/practice/CE351_published.json` (one per topic, options reordered) and keep them in `data/student_test/CE351_quiz.md`.

## Feedback questions

1. How useful was PrepPath for preparing for this course? (1 not at all … 5 very)
2. Did you trust Ask's answers? Did the cited pages help? (1 … 5, and why)
3. Was the study plan sensible for your exam date and hours? (1 … 5)
4. What confused you or did not work?
5. What one thing would make you use it before the exam?
6. Would you use it for your own exams? (yes / maybe / no)

## Recording results

Keep the sheets in `data/student_test/` (git-ignored: never committed). One line per student, without names:

| Student | Course | Forms | Before /6 | After /6 | Asked (cited / general / declined / error) | Stuck at | Useful 1–5 | Trust 1–5 | Plan 1–5 | Would use |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | CE 361 | A→B | | | | | | | | |

The owner reports the summary (median before and after, the main problems found, what was fixed) in `docs/evidence.md` under "Student feedback" and in `docs/evaluation.md`, in words like "5 students, one session, early evidence only". Errors students hit also show on Admin → Monitoring and the error log.
