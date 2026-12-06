<div align="center">

# PrepPath

**An exam-prep study assistant that answers from your own course material, and shows the page.**

A study plan, lessons, practice, mock papers and a doubt chat, all built from a course's lecture notes and past papers.
Built for IIT Kanpur courses: CE 361 Engineering Hydrology and CE 351 Foundation Design.

[![Tests](https://github.com/abhiram1385/PrepPath/actions/workflows/tests.yml/badge.svg)](https://github.com/abhiram1385/PrepPath/actions/workflows/tests.yml)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)
![Tests](https://img.shields.io/badge/automated%20tests-881-brightgreen)

</div>

<p align="center">
  <a href="https://preppath-iitk.streamlit.app"><img src="docs/walkthrough/00_cover.png" alt="PrepPath's guest login page next to the title" width="100%"></a>
</p>

> [!IMPORTANT]
> ### Try it live. No sign-up needed.
> **[preppath-iitk.streamlit.app](https://preppath-iitk.streamlit.app)**
>
> 1. Open the link and click the **Guest** tab.
> 2. The username and password are already filled in. Click **Log in as guest**.
> 3. Pick a course (CE 361 or CE 351) and open **Ask a doubt**.
>
> Regular accounts are for IITK students (`@iitk.ac.in`); the guest account is for visitors. Guests share one account: your Ask chats stay private to your browser, but the plan, practice and mock results are shared with other guests, so please do not type anything personal. Guests also share a limit of 30 questions a day; the other pages keep working if it runs out. The app is on a free host, so after a quiet spell it may take up to a minute to wake up.

## Take the tour

Twelve screens of the student's path, in order. The numbers on each screen match the notes beside it. [Download the tour as a PDF.](docs/walkthrough/PrepPath_walkthrough.pdf)

### 1 · Start: log in, or look around as a guest
![Login page with the Guest tab: details filled in, one click to try the app](docs/walkthrough/01_login.png)

### 2 · Plan: a 10-minute diagnostic
![Diagnostic: one question per topic, with a "Not studied yet" option that helps the plan](docs/walkthrough/02_diagnostic.png)

### 3 · Plan: a plan for every day until the exam
![Today's plan: readiness, days to the exam, an honest warning when time is short, and today's tasks](docs/walkthrough/03_plan.png)

### 4 · Learn: every topic, ranked by past papers
![Topic list ordered by study order or by past-paper weight, with coverage of the course material](docs/walkthrough/04_topics.png)

### 5 · Learn: lessons written from your course material
![A lesson: study-first guidance, past-paper weight, coverage, and page citations on every point](docs/walkthrough/05_lesson.png)

### 6 · Practise: one step at a time
![A practice question with a hint, a next step and a full solution that open only when asked, and a numeric answer marked by code](docs/walkthrough/06_practice.png)

### 7 · Practise: mock papers in the real exam's format
![A mock endsem with the real marks, parts, time and negative marking, and a running clock](docs/walkthrough/07_mock.png)

### 8 · Practise: results that show what to revise
![Mock results: score, part by part, what negative marking took, and each topic from weakest first](docs/walkthrough/08_results.png)

### 9 · Ask: a doubt, or a suggestion to start from
![The Ask page: four pages in the side panel, conversation starters, hint mode, a daily limit and saved chats](docs/walkthrough/09_ask.png)

### 10 · Ask: answers from your own notes, with the page
![A cited answer with its source file and page, three follow-up questions and a report button](docs/walkthrough/10_answer.png)

### 11 · Ask: honest about where an answer comes from
![An answer outside the notes labelled as a general answer, and a request to write an assignment declined](docs/walkthrough/11_honest.png)

### 12 · Run: an admin page to keep it healthy
![The admin page: monitoring figures and email error alerts with a test button](docs/walkthrough/12_admin.png)

## What is under the hood

```mermaid
flowchart LR
    S((Student)) --> App["Streamlit app"]
    App -->|"login, plan, progress"| DB[("Supabase<br/>Postgres, Auth,<br/>row-level security")]
    App -->|"hybrid search"| Q[("Qdrant Cloud")]
    App -->|"rewrite, answer, tools"| G(["Gemini"])
    L["Laptop pipeline:<br/>Drive, parse and OCR, chunk,<br/>embed, owner review"] -->|"approved chunks"| Q
    L -->|"approved lessons,<br/>questions, mock papers"| DB
```

The full diagram and a table of every component are in [docs/architecture.md](docs/architecture.md).

- **Cited answers, or an honest label.** Ask answers from the course passages first and cites the file and page. What the notes do not cover is marked "Beyond your course material" or given as a labelled general answer; graded work and off-topic requests are declined.
- **Retrieval written and measured, not borrowed.** Dense vectors and BM25 are merged by our own reciprocal rank fusion, then re-ordered by a cross-encoder. Eight configurations were benchmarked on recall, ranking quality, speed and memory before the choice. Chunking, fusion, citations, refusal and the planner are our own code: no LangChain or LlamaIndex.
- **An agent with a leash.** Gemini may call three tools of ours (search the course again, a restricted calculator that is never run as code, past-paper lookup), at most 3 tool turns, and the steps are shown under the answer. It was measured before it was switched on: the answers were as often right (88 of 89 numericals either way) at about 1.9 model calls per answer instead of 1.0, so it ships for the visible steps and not as an accuracy claim.
- **AI writes once; people approve; code runs the student's day.** Topics, lessons, practice and mock papers are drafted with Gemini, checked by code (citations, numbers, a restricted calculator that recomputes every answer, a second independent solve for mock questions) and approved by the owner before any student sees them. Planning, marking and mastery are plain code, so Ask is the only place a student meets AI.
- **Data protected by the database.** Students use the publishable key only; row-level security decides what each account may read or write, sign-up is IITK-only, and an admin-only layer sits behind the Admin page. A two-account check passed 49 of 49 automated checks, plus a manual two-browser check, against the live project (2026-12-04).
- **Run like a service.** An Admin page with monitoring (model calls, search and answer times), email alerts when one kind of error repeats (decided inside Postgres under a lock, so a burst sends one email), a backup whose restore is tested on an empty copy, and GitHub Actions running every test on each push.

## Measured

| What | Result |
|---|---|
| Right page among the top 5 passages (recall@5) | CE 361 **100%** (33 questions), CE 351 **93%** (15) |
| Original design: answer what the course covers, decline what it does not | **100%** on both courses, against 62% and 54% for the same model without the course material. Measured before Ask changed on 2026-12-04 to answer beyond the notes with a clear label instead of declining; the row below measures the new behaviour |
| Student-style conversations Ask actually helped with (cited or labelled general answer) | CE 361 13 of 21 → **21 of 21**; CE 351 9 of 17 → **17 of 17** |
| Answers graded faithful to their cited pages, by hand | **12 of 12** (CE 361), **6 of 6** (CE 351), and **6 of 6** more for answers that used tools |
| Practice numericals answered correctly, agent on or off | **88 of 89** each, scored against corrected answer keys (three published keys were wrong) |
| Automated tests | **881**, run on GitHub Actions on every push |

These sets are small, and the questions were drafted with an LLM from the indexed pages, checked by code and approved by the author, so treat the figures as a regression check and not as a benchmark. The caveats and the raw tables are in [docs/evaluation.md](docs/evaluation.md).

## Scale and honesty

- **Content:** CE 361 has 21 topics, 20 lessons, 80 practice questions and a mock midsem and endsem; CE 351 has 26 topics, 26 lessons, 102 practice questions and a mock midsem. About 1,300 chunks of approved course material are indexed.
- **Use so far:** a pilot used by the author and two coursemates. It has not had a formal student test.
- **Known limits** (handwritten scans read by OCR, free-tier AI and hosting, shared guest limit) are written down in [docs/limitations.md](docs/limitations.md).

## Run it yourself

The course material and the keys are not in this repository, so the app needs your own course folders and accounts. Follow [docs/setup.md](docs/setup.md) (Python 3.13), then [docs/deploy.md](docs/deploy.md) for login and deployment, and [docs/add_course.md](docs/add_course.md) to add a course.

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

| File | Installs |
|---|---|
| `requirements.txt` | The deployed app |
| `requirements-ingest.txt` | The app plus laptop-only ingestion and parsing |
| `requirements-dev.txt` | The app plus testing tools |
| `requirements-ci.txt` | What the tests need on GitHub Actions (no Docling models) |
| `requirements-lock-windows.txt` | Record of the exact versions installed on Windows |

## Layout

| Path | Contents |
|---|---|
| `streamlit_app.py` | App entry point: Today's plan, Learn, Practice and Ask |
| `app/` | Streamlit screens |
| `preppath/` | Core code and `config.py` (every model name, threshold and limit) |
| `supabase/` | Database tables, data protection and sign-up rule (SQL) |
| `scripts/` | Commands run on the laptop |
| `tests/` | Tests (`test_end_to_end.py`: the whole student flow) |
| `.github/workflows/` | Tests on GitHub Actions |
| `docs/` | Specification, plan, guides, architecture, evaluation, limitations, demo, evidence |
| `data/` | Course links and downloaded material (not committed) |

## Documentation

[Specification](docs/PROJECT.md) · [Plan and phases](docs/plan.md) · [Evidence log](docs/evidence.md) · [Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md) · [Limitations](docs/limitations.md) · [Ingestion](docs/ingestion.md) · [Indexing](docs/indexing.md) · [Chat](docs/chat.md) · [Topics](docs/topics.md) · [Lessons](docs/lessons.md) · [Practice](docs/practice.md) · [Mock papers](docs/mock.md) · [Deploy](docs/deploy.md) · [Add a course](docs/add_course.md)

<details>
<summary><b>Build log: what each phase added (phases 0 to 11)</b></summary>

Phase 0 (setup) is done. Phase 1 (Drive ingestion) is done for CE 361: 63 files fetched, hand-labelled and reviewed, 61 approved. Phase 2 (parsing, chunking and a local search index) is done: 712 pages in 795 chunks. Phase 3 (the doubt chat) is done: the app searches the course's pages and links each source page. Written answers come from Gemini (free tier), allowed by the owner on 2026-12-02, with a citation for every claim from the material; since 2026-12-04 a question the material does not cover gets a general answer clearly labelled "Not from your course material", and off-topic questions are declined. Phase 4 (login and deployment) is done: IITK-only login with a separate PrepPath password, each student's data protected by the database, a daily question cap and a report button. Supabase login and email work. The approved typed course material (690 chunks from 47 files) is in Qdrant Cloud, and the app runs on Streamlit Community Cloud for IITK accounts. Phase 5 (topics and past papers) is done: 21 reviewed CE 361 topics with prerequisites and a study order, 39 past-paper questions split from the typed papers, each topic's share of past-exam marks and how well the material covers it, shown on a read-only Topics page in the app ([docs/topics.md](docs/topics.md)). Phase 6 (lessons) is done: 20 CE 361 topics have a detailed lesson written from the course's own pages, every point citing its page, checked by our code and approved by the owner before students see it ([docs/lessons.md](docs/lessons.md)). Phase 7 (study plan and practice) is done: a diagnostic, a day-by-day plan from the exam date, daily hours, past-paper weights and prerequisites, and practice questions with a hint ladder, all marked and planned by our own code ([docs/practice.md](docs/practice.md)). Phase 8 (mock papers) is done: a timed mock midsem and endsem that follow the real papers' marks, parts, question types, time and negative marking, written by AI once, checked by our code and an independent solve, approved by the owner, then marked by our own code with results per topic that update the study plan ([docs/mock.md](docs/mock.md)). Progress is tracked in [docs/plan.md](docs/plan.md).

Phase 9 (complete and ship) is done: an Admin page for admin accounts (reported answers, monitoring, published content), one laptop admin app for every review page, and one command that takes a course from its Drive folders to the cloud index, stopping for the owner's review and resuming after a failure (`scripts.pipeline`). An end-to-end test runs the whole student flow, and GitHub Actions runs every test on each push, with no secrets (`.github/workflows/tests.yml`). The Admin page shows model calls and answer times, and `scripts.backup` saves the database to the laptop and tests a restore on a copy (docs/deploy.md, section 15). Ask chats are saved for each student and listed in the side panel to open again or delete (`0009_chat_history.sql`, docs/deploy.md, section 14). Visitors can log in as a shared **guest** account from the Guest tab, with its details filled in; each guest browser sees only its own chats (`0010_guest_chats.sql`, docs/deploy.md, section 16). A new Ask chat opens with four conversation starters on the course's most-asked topics, and Ask stands out in the side panel as **Ask a doubt** (docs/chat.md). Phase 11 emails the owner when one kind of error repeats (5 in 15 minutes; at most one per kind an hour and 6 a day), decided by the database and sent through Gmail, with an Alerts list and a test button on the Admin page (`0011_alerts.sql`, docs/deploy.md, section 17).

Phase 10 (agentic Ask) is done: before answering, the AI may ask PrepPath to search the course again, work out numbers with PrepPath's own calculator, or look up past-paper questions, at most 3 times, and the steps are shown under the answer. Measured before and after on 89 practice numericals and the student-style conversations: as often right as before, at about two AI calls per answer instead of one; on since 2026-12-05 (`AGENT_ENABLED` in `preppath/config.py`; [docs/evaluation.md](docs/evaluation.md) section 7).

</details>

## Material and privacy

Course material, credentials and student data are never committed to this repository. The screenshots in `docs/walkthrough/` show short excerpts of AI-generated lessons, questions and answers made from the course material, shown here to demonstrate the app; the course files themselves are not in the repository. How the material is used is written in [docs/limitations.md](docs/limitations.md#permissions).
