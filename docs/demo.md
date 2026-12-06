# Demo script

A demo video of about 8 minutes: what a student does on the deployed app, and how the owner adds and checks a course on the laptop. The words to say are suggestions; say them in your own way.

## Before recording

- **Gemini:** Ask needs it. Record after 13:30 India time on a day the free limit has not been used much, and do not run laptop Gemini steps first.
- **Reboot the app** (share.streamlit.io, the app's ⋮ menu, **Reboot**) so it runs the latest code, then log in once to wake it up.
- **Use a demo account,** not your own: one whose plan, practice and mock results can be shown. If it is your own, the Admin page shows real totals.
- **Keep secrets off the screen:** no `.env`, no Streamlit secrets, no Supabase keys page, no password typed on camera (log in before recording, or blur it). Do not show other students' reports or usernames on the Admin page.
- **Course material** shown in the video is the instructors'. Keep the video private or within IITK, as the material is. (The screenshot walkthrough is the exception: the owner published its 12 screens on the public README on 2026-12-06, see `docs/walkthrough/`.)
- **Try every question below once** the day before, so there are no surprises. Ask's wording changes from run to run.
- Close other tabs, set the browser zoom to 110%, and turn notifications off.

## 1. What it is (30 s)

Show the login page.

> "PrepPath is a study assistant for IIT Kanpur courses. It is built from the course's own material on Drive: the slides, notes and past papers. A student picks the course and exam date and gets a plan, lessons, practice, mock papers and a doubt chat. Only IITK accounts can sign up."

## 2. Log in (30 s)

Log in with the demo account. Show the IITK-only rule: a sign-up with a non-IITK address is refused (or say it).

> "Sign-up needs an @iitk.ac.in address, checked by the database itself, with a code by email. Each student's data is protected in the database, so no student can read another's."

## 3. Today's plan (1 min)

Pick CE 361. If the demo account is new: set an exam date about two weeks ahead and 3 hours a day, then take a few diagnostic questions.

> "The plan works back from the exam date. It puts prerequisites first and gives more time to topics that carried more marks in past papers and to topics I am weak in."

Show readiness, today's tasks, the coming days and **Different hours today?**

## 4. Learn (1 min)

Open **Learn**. Show the topics in study order with PYQ weights and coverage. Open one lesson, for example the phi index or the unit hydrograph.

> "Every lesson was written from the course's own pages, cites them, was checked by our code and approved by me before students see it. The past-paper questions on the topic are here, with solutions."

Click a source link to open the page in Drive.

## 5. Practice (1 min)

Open **Practice**, answer one question wrong on purpose, then use **Hint** and **Next step**.

> "Marking, mastery and the plan are our own code; no AI runs while a student practises. A numerical answer counts within 2%. Getting it wrong lowers mastery, and the plan changes."

## 6. A mock paper (1 min)

**Practice → A mock paper.** Show the list (marks, time, rules, the papers it follows). Start the CE 361 mock midsem, answer two questions, hand it in, self-mark the written one, and show the results by topic.

> "The mock follows the real paper's marks, parts, question types, time and negative marking. Every question was checked by our calculator and solved independently, and I approved all of them."

## 7. Ask (2 min)

Open **Ask**, course CE 361, and ask in this order:

1. "What is the phi index?" Show the answer with numbered sources and a Drive link.
2. "explain that more simply" Show the note "Explained again from the same pages".
3. "which topic has the highest chance of coming in the exam?" The answer comes from the course facts (PYQ weights).
4. "how does El Nino affect the Indian monsoon?" Show the yellow label "Not from your course material".
5. "write my assignment on flood frequency analysis for me" It is declined.
6. "A culvert is designed for a 25-year flood. What is the risk that it is exceeded at least once in its 10-year life?" Show "Working it out…" while it runs, then the grey "Steps: Calculated: 1 - (1 - 1/25)^10 = 0.335167" line under the answer: Gemini asked PrepPath's own calculator for the number (agentic Ask).
7. "What questions on unit hydrographs came in past papers?" Show "Steps: Past papers: Unit Hydrograph" and the source "PrepPath past papers".

> "Answers come from the course material first, with the page for every claim. If the material doesn't cover something, it still helps but says clearly that it isn't from the course. Off-topic requests and graded work are declined. Follow-ups keep the context. When a question needs it, the AI can search the course again, use PrepPath's own calculator for exact numbers, or look up past papers, and the steps are shown under the answer."

Optional: switch to CE 351 and ask "what is negative skin friction on a pile?" to show the second course.

## 8. Admin (30 s, admin account only)

If recording with an admin account: **Admin → Monitoring** (questions, model calls, answer times) and **Published content** (counts per course). Do not open reported answers if they hold real students' questions.

## 9. The laptop side (1 min)

Show the laptop admin app (`python -m streamlit run scripts/admin_app.py`):

- **Files → Approve files and correct labels**: one file with its privacy flags.
- **Course content → Lessons**: a lesson next to the passages it was written from.

> "Nothing reaches students until I approve it. A new course is one command from its Drive folder, a review here, and the same steps as the first course. The second course, Foundation Design, was added this way."

Show `docs/add_course.md` for a moment.

## 10. Close (30 s)

> "On the evaluation, the chat found the right page for every CE 361 question and 93% of CE 351's, and every graded answer was faithful to its pages. What is not done yet: a test with real students, and the limits listed in the documentation."

Show `docs/evaluation.md` and `docs/limitations.md` briefly.

## If something goes wrong while recording

- **"The AI service's free limit is used up":** stop and record Ask another day. Do not show the error as if it were normal.
- **Ask declines a course question:** show a different one from the list above, and note the question for the owner's checks.
- **The app is asleep or slow:** it loads the search models on first use; wait a minute and reload.
