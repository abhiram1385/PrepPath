# Login and deployment (Phase 4)

What you set up, in order. Everything here uses free plans; nothing needs a credit card or a domain. Steps marked **(laptop)** run from `C:\PrepPath`.

Until step 2 is done, the chat on the laptop opens only in laptop mode: add `PREPPATH_NO_LOGIN=1` to `.env`. Remove that line when Supabase is set up. The deployed app never has it.

## 1. Supabase project

1. Create a free account at supabase.com and a new project. Choose the region closest to India (Mumbai, if offered). The privacy notice names the region from `DATA_LOCATION` in `preppath/config.py` (now Tokyo, Japan); change it if the project moves. Keep the database password in your password manager; the app does not need it.
2. In **Project Settings > API Keys**, copy the project URL and the **publishable** key into `.env`:
   ```
   SUPABASE_URL=https://<your-project>.supabase.co
   SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
   ```
   Never put the secret key (`sb_secret_...`) or `service_role` key in the app or its Streamlit secrets: they bypass the data protection. The one exception is the laptop's `.env` for `scripts.topics publish` (section 8).

## 2. Tables, data protection and the IITK-only rule

1. Open **SQL Editor**, paste the whole of `supabase/migrations/0001_phase4.sql`, and run it. It creates four tables (students, usage, reports, errors), turns on row-level security so each student reads only their own rows, adds the daily question cap, and adds the sign-up hook.
2. **Authentication > Hooks**: add a **Before User Created** hook of type **Postgres**, function `public.hook_iitk_only`. From then on Supabase itself refuses any address that is not `<username>@iitk.ac.in`.
3. **Authentication > Sign In / Providers > Email**:
   - Email sign-ups and the Email provider: on.
   - Minimum password length: **10** (the app checks the same).
   - Email OTP expiration: **900** seconds (15 minutes) is enough.
   - Email OTP length: the default is **8** digits; the app accepts 6 to 10.
4. The email templates come after step 3: Supabase locks them until custom SMTP is set up, and its default "Magic link" email holds only a link, which the app cannot use.

## 3. Email sending (custom SMTP)

Supabase's own email only reaches members of the Supabase project team, and only 2 emails an hour. Other students need custom SMTP.

Recommended, because it needs no domain: a **new Gmail account only for PrepPath** (not your personal one).

1. Create the Gmail account, for example `preppath.codes@gmail.com` (any free name).
2. Turn on **2-Step Verification** for it, then create an **app password** (Google Account > Security > App passwords). Google shows 16 letters once; keep them in your password manager.
3. In Supabase, **Authentication > Emails > SMTP Settings**: enable custom SMTP with
   - host `smtp.gmail.com`, port `587`;
   - username: the Gmail address; password: the app password;
   - sender email: the same Gmail address; sender name: `PrepPath`.
4. **Authentication > Emails > Templates** (unlocked once SMTP is on): the app uses codes, not links. In both **Confirm sign up** and **Magic link or OTP**, replace the body with:
   ```
   <p>Your PrepPath code is <strong>{{ .Token }}</strong></p>
   <p>It works for 15 minutes. If you did not ask for it, ignore this email.</p>
   <p>PrepPath will never ask for your IITK password.</p>
   ```
   Subject: `Your PrepPath code`. Leave no link in these templates.
5. **Authentication > Rate Limits**: emails per hour is 30 with custom SMTP; enough for a pilot.
6. Test it at once (step 5): send a code to your own IITK address and check that it arrives, including the spam folder. IIT Kanpur's mail server may delay or filter mail from a new sender.

Why not the others (checked 2026-12-02, details in [evidence.md](evidence.md)): Resend needs a domain you own; Brevo (300 a day) and Mailjet (200 a day) can send from a single verified address, but a gmail.com address sent through their servers fails Google's sender checks (DMARC) and is likely to be filtered; SMTP2GO does not accept Gmail sign-ups. If Gmail does not deliver, the reliable fix is a cheap domain of your own with Brevo; that is a paid item, so it is your decision.

## 4. Qdrant Cloud (the course index)

1. Create a free account at cloud.qdrant.io (no credit card) and a free cluster. Copy its URL and an API key into `.env`:
   ```
   QDRANT_URL=https://<cluster>.cloud.qdrant.io:6333
   QDRANT_API_KEY=...
   ```
   A free cluster is suspended after a week without use and deleted after four weeks if not reactivated. The deployed app's searches count as use.
2. **(laptop)** See what would be uploaded. Nothing leaves the laptop:
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.upload_index run --course CE361
   ```
   Scanned and handwritten files (most likely students' notes, and textbook pages in Practice Problems 3 and 7) and files with privacy flags stay out by default. The report is `data/reports/CE361_cloud_upload.md`.
3. **(laptop)** Only after the instructors' permission is confirmed (record it in [evidence.md](evidence.md)):
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.upload_index run --course CE361 --permission-confirmed
   ```
   Add `--include-scans` only once the writers of the handwritten notes agree. Run it again after re-indexing; it keeps the cloud copy equal to the selection.

Close the chat app before uploading: only one program can open the local index at a time.

## 5. Try login on the laptop

1. **(laptop)** Remove `PREPPATH_NO_LOGIN` from `.env` and start the app:
   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
   ```
2. Under **New account or forgot password**, enter your IITK username, get the code, set a PrepPath password. Then ask a friend who is **not** on the Supabase team to do the same: that proves custom SMTP works.
3. **(laptop)** Put both test logins in `.env` (test accounts only, never another student's real password), then run the protection check:
   ```
   TEST_USER_1_EMAIL=<you>@iitk.ac.in
   TEST_USER_1_PASSWORD=...
   TEST_USER_2_EMAIL=<friend>@iitk.ac.in
   TEST_USER_2_PASSWORD=...
   ```
   ```powershell
   .\.venv\Scripts\python.exe -m scripts.check_supabase run
   ```
   Every line must say PASS: visitors read nothing, student B cannot read or change student A's rows, the question count cannot be edited directly, and a non-IITK sign-up is refused. Remove the test passwords from `.env` afterwards, or change those accounts' passwords.

## 6. Deploy on Streamlit Community Cloud

1. Check the files for secrets, course material and student data, then commit and push to GitHub.
2. At share.streamlit.io, sign in with GitHub. For a private repository, first allow private repositories: your username (upper left) > **Settings** > **Linked accounts** > **Source control** > **Connect here**, then reload. Create an app from the repository: branch `main`, main file `streamlit_app.py`. Under **Advanced settings**, choose **Python 3.13** (the form may offer a newer default) and paste the secrets (taking a screenshot replaces the clipboard, so paste first):
   ```toml
   SUPABASE_URL = "https://<your-project>.supabase.co"
   SUPABASE_PUBLISHABLE_KEY = "sb_publishable_..."
   QDRANT_URL = "https://<cluster>.cloud.qdrant.io:6333"
   QDRANT_API_KEY = "..."
   ```
   Add `GEMINI_API_KEY = "..."` as well: Gemini is allowed (`LLM_ALLOWED = True` in `config.py`).
3. The app installs `requirements.txt` (no parsing libraries) and downloads the three small search models on first start, which takes a few minutes. The free host has about 690 MB to 2.7 GB of memory; if the app restarts with a memory error, the models or the index need to be made smaller.
4. Copy the app's address into Supabase **Authentication > URL Configuration > Site URL**.

## 7. Check the deployed app

- Log in as both test users; ask a few CE 361 questions; open a cited page in Drive.
- Use **Report a problem** once and look for the row in Supabase (**Table Editor > reports**).
- Then the 5-student test: note where they get stuck, and record a short backup demo video.

## 8. Topics and past-paper questions (Phase 5)

1. **SQL Editor**: paste the whole of `supabase/migrations/0002_phase5.sql` and run it. It creates `topics` and `questions`, which signed-in students can read but not change.
2. **Project Settings > API Keys**, the secret keys section: create a new secret key named `preppath-laptop` (a key of its own, so it can be deleted without touching anything else). Copy it into the laptop's `.env` as `SUPABASE_SECRET_KEY=` and nowhere else: not in chat, not in the Streamlit secrets, not in Git.
3. Show what would be written, then write it:

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.topics publish --course CE361
   .\.venv\Scripts\python.exe -m scripts.topics publish --course CE361 --write
   ```

   Only reviewed topics and questions marked reviewed are written, and the PYQ weights are counted from the reviewed questions only. Rows no longer on the laptop are removed. Run it again after each correction.
4. If the secret key ever leaks: create a new one, put it in `.env`, then delete the old one in the same page.

## 9. Lessons (Phase 6)

1. **SQL Editor**: paste the whole of `supabase/migrations/0003_phase6.sql` and run it. It creates `lessons`, which signed-in students can read but not change. Check in the **Table Editor** that `lessons` is listed (an editor that says "Success" after a failed paste creates nothing).
2. Review the lessons on the laptop (`scripts/lessons_app.py`, see [lessons.md](lessons.md)). Only approved lessons are written.
3. Show what would be written, then write it (same secret key as section 8):

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.lessons publish --course CE361
   .\.venv\Scripts\python.exe -m scripts.lessons publish --course CE361 --write
   ```

   Lessons no longer approved are removed from Supabase. Run it again after each review.
4. `scripts.check_supabase run` now also checks that visitors cannot read `lessons` and that students can read but not change it.
5. After a push that changes several files, the running app can mix new and old code (for example a `TypeError` at a call whose arguments changed). Reboot it: share.streamlit.io, the app's **⋮** menu, **Reboot**. Students are logged out by a reboot.

## 10. Study plan and practice (Phase 7)

1. **SQL Editor**: paste the whole of `supabase/migrations/0004_phase7.sql` and run it. It adds practice columns to `questions` (read-only for students, as before) and four tables for each student's own study data: `study_settings`, `mastery`, `attempts` and `lesson_reads`. A student can read and write only their own rows. Check in the **Table Editor** that the four tables are listed.
2. Review the practice questions and past-paper hints on the laptop (`scripts/practice_app.py`, see [practice.md](practice.md)). Only approved ones are written.
3. Show what would be written, then write it (same secret key as section 8):

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.practice publish --course CE361
   .\.venv\Scripts\python.exe -m scripts.practice publish --course CE361 --write
   ```

   This writes all of the course's question rows. `scripts.topics publish --write` writes only the past-paper rows (without hints), so run `scripts.practice publish --write` after it.
4. `scripts.check_supabase run` now also checks that visitors cannot read the four study tables.
5. After pushing, reboot the app (section 9, step 5). The app now opens on **Today's plan**; the chat is the **Ask** page.
6. **"Today I have X hours"**: paste and run `supabase/migrations/0005_hours_today.sql` (two columns on `study_settings`: `today_date`, `today_hours`). Run it **before** pushing the code that uses them, or saving today's hours fails.
7. Before inviting students: the two-account check. Log in as two test accounts in two browsers; each sets a different exam date and answers a practice question. Each must see only their own plan and answers.

## 11. Mock papers (Phase 8)

1. **SQL Editor**: paste the whole of `supabase/migrations/0006_phase8.sql` and run it **before** pushing the code. It adds `mock_papers` (read-only for students, written by the laptop's secret key) and `mock_attempts` (each student's own; the start time is set by the database and students cannot change it). Check in the **Table Editor** that both tables are listed.
2. Review the papers on the laptop (`scripts/mock_app.py`, see [mock.md](mock.md)). Only papers whose every question is approved are written.
3. Show what would be written, then write it:

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.mock publish --course CE361
   .\.venv\Scripts\python.exe -m scripts.mock publish --course CE361 --write
   ```

4. After pushing, reboot the app (section 9, step 5). The mock papers are on **Practice → A mock paper**.
5. `scripts.check_supabase run` now also checks that student B cannot read or change student A's mock attempt and that a student cannot move their own start time.

## 12. Admin page (Phase 9)

1. **SQL Editor**: paste the whole of `supabase/migrations/0007_phase9_admin.sql` and run it **before** pushing the code. It adds the `admins` table (nobody can add themselves), `is_admin()`, admin-only reading of every report and of the error log, marking a report handled, and daily totals of questions asked (totals only).
2. Make your own account an admin. In the **SQL Editor**, with your IITK username in place of `YOUR_USERNAME`:

   ```sql
   insert into public.admins (user_id)
   select id from auth.users where email = 'YOUR_USERNAME@iitk.ac.in'
   on conflict do nothing;
   select count(*) from public.admins;
   ```

   The count should be 1. Only add accounts you trust; remove one with `delete from public.admins where user_id = (select id from auth.users where email = '...');`.
3. After pushing, reboot the app (section 9, step 5) and log in again: the sidebar shows **Admin** (Reported answers, Monitoring, Published content). Students never see it, and the database refuses its reads for them.
4. The test accounts for `scripts.check_supabase` must **not** be admins; the check now also confirms that a student cannot make themselves an admin, mark a report handled or read the totals.
5. On the laptop, every review page is in one app: `python -m streamlit run scripts/admin_app.py` (files and labels, chunks, topics and PYQ tags, lessons, practice questions and hints, mock papers).

## 13. Monitoring (Phase 9)

1. **SQL Editor**: paste the whole of `supabase/migrations/0008_phase9_monitoring.sql` and run it **before** pushing the code. It adds four totals to each student's day in `usage` (answers, model calls, search time, answer time), a function that adds one answer to the caller's own day only, and a new `admin_usage()` that returns them to admins.
2. After pushing and rebooting, **Admin → Monitoring** shows model calls (Gemini requests) for the last 14 days and the average search and answer times, overall and per day. Days before 0008 show their questions with no times.
3. If the code is pushed before 0008 is run, nothing breaks: answers are not counted (the call fails quietly) and the monitoring table shows no times.
4. `scripts.check_supabase` also checks that a visitor cannot record an answer and that a student can.

## 14. Saved Ask chats (2026-12-05)

1. **SQL Editor**: paste the whole of `supabase/migrations/0009_chat_history.sql` and run it **before** pushing the code. It adds the `conversations` table: one row per chat (course, title, the messages as JSON), which each student reads, changes and deletes only for themselves. Admins and the laptop's secret key get no access. The database sets the time of each change and refuses more than 500 chats per student.
2. After pushing and rebooting, log in: the side panel shows **Chats** under Privacy, with **New chat** and the student's chats, newest first. Ask a question, log out and in again: the chat is still listed and opens with its answer, sources and suggestions; a follow-up carries on from it. Each chat's ⋮ menu has **Delete**.
3. If the code is pushed before 0009 is run, nothing breaks: the side panel says "Saved chats are not available right now", the chat works as before, and each answer shows "This chat could not be saved" (logged as `chat_save` in the error log).
4. `scripts.check_supabase` also checks that a visitor reads no chats, that a student can save one, and that student B cannot read, change, delete or take over student A's chat, or save one as A. The check deletes its own chat again.
5. The privacy notice now lists the saved chats (it used to say the chat was not stored).

## 15. Backup and restore (Phase 9)

Supabase's free plan keeps no backups you can download; its documentation asks free projects to export their data themselves. `scripts.backup` does that with PostgreSQL's own tools. A backup is the data of every PrepPath table and the logins (`auth.users`, `auth.identities`); the tables themselves come from our migrations. It holds student data and password hashes, so it stays in `data/backups/` on the laptop and is never committed.

1. **Tools.** Install PostgreSQL's command line tools (`pg_dump`, `psql`) from postgresql.org → Download → Windows (the installer). In the component list, keep only **Command Line Tools** if it offers the choice. Then `python -m scripts.backup tools` shows which ones it found; `pg_dump` must be the same major version as the Supabase database or newer.
2. **Live connection string.** Supabase dashboard → **Connect** → **Session pooler** → copy the URI and put your database password in place of `[YOUR-PASSWORD]` (forgotten: Database settings → reset the database password). Add it to `.env` as `SUPABASE_DB_URL=...`. Never in the Streamlit secrets: the app never needs it, and a test fails if app code mentions it.
3. **Back up:** `python -m scripts.backup run`. It prints the rows of each table and saves `data/backups/<time>/data.sql` and `manifest.json`.
4. **Test a restore on a copy, never on the live project.** Create a second, empty free project (for example `preppath-restore-test`, same region). Put its Session pooler URI in `.env` as `SUPABASE_COPY_DB_URL=...`. Run `python -m scripts.backup restore --from data/backups/<time>` and type the copy's project ref when asked. It runs the migrations 0001 onwards, loads the data with triggers off (as Supabase's own restore guide does) and compares every table's rows with the backup. It refuses the live project.
5. Afterwards, pause or delete the copy project in its settings, and remove `SUPABASE_COPY_DB_URL` from `.env`. Back up again before any risky change (a new migration, key rotation) and before inviting students.
6. Restoring after a disaster: make a new project, run the restore into it as in step 4, set up the IITK-only hook, email and keys again (sections 1–3), and point the app's secrets at the new project.

## 16. Guest account for visitors (2026-12-06)

Visitors log in as one shared account, **guest**, from the **Guest** tab of the login page, where the username and password are already filled in: no sign-up, no code by email.

1. **SQL Editor**: paste the whole of `supabase/migrations/0010_guest_chats.sql` and run it **before** pushing the code. It adds a `guest_key` column to `conversations`, so each guest browser's chats are kept apart, and lets each guest browser keep up to 500 chats. Students' chats are unchanged.
2. **Create the account**: Supabase dashboard → **Authentication** → **Users** → **Add user** → **Create new user**. Email `guest@iitk.ac.in`, a password of at least 10 characters, and tick **Auto Confirm User**. No mailbox is needed: the guest never gets a code by email (the app refuses one for this username).
3. **Streamlit secrets**: add `GUEST_PASSWORD = "..."` with the same password (and the same line in `.env` to try it on the laptop). Without it the Guest tab is not shown. The password is shown to every visitor on the page, so it is not a secret, but it stays out of the code so it can be changed any time (change it in Supabase and in the secrets).
4. After pushing and rebooting: the login page has a **Guest** tab with the details filled in; **Log in as guest** opens the app as **guest**, with a note in the side panel that the account is shared. Ask a question, reload the page and log in as guest again: the chat is listed. In another browser (or a private window) the guest's chat list is empty.
5. How chats are kept apart: each browser that logs in as the guest gets a random key, kept in the browser (local storage and a cookie, `preppath_guest`, a year) and sent to the app by a small fixed script of ours (a Streamlit component; the app does not receive the browser's cookies on Community Cloud). PrepPath lists, opens, changes and deletes only the guest chats with that key. To the database all guests are one account, so this separation is done by PrepPath's code, not by row-level security; visitors never reach the database directly. Clearing the site's data starts an empty list.
6. Shared by all guests: the daily question cap (30 a day in total, which also protects the free Gemini limit), the study plan, practice results and mock attempts. Wrong passwords for "guest" never lock the account. The guest is not an admin.
7. If the code is pushed before 0010 is run, students are not affected; guests' chats are not saved ("This chat could not be saved") and their side panel says "Saved chats are not available right now".

## 17. Error alerts by email (Phase 11)

When one kind of error (for example `llm`, Gemini failing) happens 5 times within 15 minutes, PrepPath emails you. Then that kind stays quiet for 60 minutes, and there are at most 6 alerts a day (tests included). The database counts and decides (`error_alert()` in 0011, the same numbers as `ALERT_*` in `preppath/config.py`); the app sends the email in the request that met the error, through Gmail. The email holds only the kind, the count, the window and the time: never a question, a student's email or a user id. A failed alert never breaks a student's page.

1. **SQL Editor**: paste the whole of `supabase/migrations/0011_alerts.sql` and run it **before** pushing the code. It adds the `alerts` table (admins read it; nobody else), `error_alert()`, `alert_result()` and `admin_test_alert()`. Nobody gains read access to the error log.
2. **Check the database rules**: paste `supabase/checks/0011_alerts_check.sql` into the SQL Editor and run it. It always ends with an **error** whose message is the result, which also undoes everything it did. Expect: after 4 errors "no alert, OK"; after 5 errors "an alert with 5 errors, OK"; right after "no alert (cooldown), OK". It sends no email.
3. **Gmail app password**: use the Gmail account that already sends the login codes (Supabase → Authentication → SMTP settings shows which). Google account → Security → 2-Step Verification must be on → **App passwords** → make one named "PrepPath alerts". You can also reuse the app password Supabase uses. Google shows it once.
4. **Secrets**, three names, in the Streamlit secrets (app → Settings → Secrets) and in the laptop's `.env`:
   - `ALERT_SMTP_USER`: the Gmail address that sends
   - `ALERT_SMTP_PASSWORD`: its app password
   - `ALERT_TO`: the address that gets the alerts (yours)
5. **Laptop test**: `.\.venv\Scripts\python.exe -m scripts.alerts test` sends one test email to `ALERT_TO` and prints whether it went (never the password or the address). Check the inbox, and spam.
6. **Push and reboot**, then on the deployed app: **Admin → Monitoring → Alerts → Send a test alert**. It should say "Test alert emailed", the email should arrive, and the list should show a `test` alert as "emailed". If it says the email failed, check the three secrets.
7. **Optional real failure** (laptop, logged-in app against the real Supabase): set a wrong `GEMINI_API_KEY` for that run only, ask 5 questions on Ask; the fifth should email an `llm` alert. Put the right key back. This leaves 5 error rows and one alert, shown on the Admin page.
8. **Switching off**: `ALERTS_ENABLED = False` in `preppath/config.py`, then push. To change the numbers, change them in both `config.py` and the function in a new migration (a test fails if they differ).
9. If the code is pushed before 0011 is run, nothing breaks: the errors are still logged, the alert question fails quietly (a line in the app's log), and the Admin page's Alerts section shows "The PrepPath database could not be reached" until 0011 is run.

## How the protection works

- The app only ever holds the **publishable** key and the student's own login token (a test fails if app code mentions the secret key). The secret key stays in the laptop's `.env` for publishing topics. Every database call runs as that student, so row-level security decides what it can read or write.
- The daily cap (`DAILY_MESSAGE_CAP`, 30 questions a day, India time) is counted by a database function; students cannot change their count.
- Supabase's per-IP limits are shared by every student, because all requests come from the app's host. The app adds its own per-username limits: 5 wrong passwords or codes in 15 minutes, 3 code emails an hour. These live in the app's memory and reset when it restarts.
- Supabase's own session time limits are paid features, so the app logs a student out after an hour without activity or 12 hours in all.
- Study data (exam date, hours, mastery, answer results, lessons marked studied) is stored per student, readable and writable only by that student. What was typed as an answer is not stored.
- Ask chats are saved per student (`conversations`, 0009), readable, changeable and deletable only by that student, not by admins. Reports keep the question, reply and sources the student chose to send; the error log never holds question text. Alerts (0011) are read by admins only; a student's session can ask whether an alert is due but gets back only numbers, never the error log.
