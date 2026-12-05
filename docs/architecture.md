# Architecture

PrepPath has two halves. **The laptop** turns a course's Drive folder into reviewed content: it fetches, checks, indexes and, with Gemini, drafts topics, lessons and questions, and nothing reaches students until the owner approves it. **The deployed app** on Streamlit Community Cloud serves that content to logged-in IITK students. Apart from Ask, it uses no AI while students use it: plans, marking and mastery are our own code.

```mermaid
flowchart LR
    subgraph Laptop["Owner's laptop (scripts/, admin app)"]
        Drive[("Google Drive<br/>course folders")] -->|read-only OAuth| Ingest["Fetch and check<br/>preppath/ingest"]
        Ingest --> Review{{"Owner's review<br/>admin app"}}
        Review -->|approved files| Index["Parse, OCR, transcripts,<br/>chunk, embed<br/>preppath/index"]
        Index --> LocalQ[("Local Qdrant<br/>data/qdrant")]
        LocalQ --> Draft["Topics, past papers, lessons,<br/>practice, mock papers<br/>preppath/topics, lessons,<br/>practice, mock"]
        Draft <-->|drafts| GeminiL(["Gemini<br/>free tier"])
        Draft --> Review2{{"Owner's review<br/>admin app"}}
    end

    subgraph Cloud["Cloud services (free plans)"]
        CloudQ[("Qdrant Cloud<br/>approved chunks")]
        Supa[("Supabase<br/>Postgres, Auth,<br/>row-level security")]
        GeminiA(["Gemini<br/>free tier"])
        Gmail(["Gmail SMTP<br/>login codes"])
    end

    Index -->|"approved, cleared files<br/>scripts.upload_index"| CloudQ
    Review2 -->|"publish --write<br/>laptop's secret key"| Supa

    subgraph App["Streamlit Community Cloud: streamlit_app.py"]
        Login["Login<br/>app/login_page.py"]
        Plan["Today's plan"]
        Learn["Learn"]
        Practice["Practice and<br/>mock papers"]
        Ask["Ask"]
        Admin["Admin"]
    end

    Student((IITK student)) --> Login
    Login --> Supa
    Supa --> Gmail
    Plan & Learn & Practice & Admin <-->|"publishable key +<br/>student's own token"| Supa
    Ask -->|search| CloudQ
    Ask -->|"rewrite, answer,<br/>tool calls"| GeminiA
    Ask -->|course facts, daily cap| Supa
```

## The laptop side

| Step | Code | What it does |
|---|---|---|
| Fetch and check | `preppath/ingest/` | Lists the Drive folders, downloads new or changed files, finds duplicates, guesses type, exam and year, flags private details (roll numbers, emails, names). Records in `data/ingest.db`. |
| Review | `scripts/admin_app.py` | The owner approves each file. Books, IS codes, student work and unchecked files can never be approved. |
| Index | `preppath/index/` | Docling and PyMuPDF read typed files; RapidOCR reads scans; typed transcripts replace handwritten pages. Our chunker splits pages into chunks of at most 1,500 characters. FastEmbed makes a dense vector (`BAAI/bge-small-en-v1.5`) and a BM25 sparse vector for each chunk, stored in the local Qdrant. |
| Upload | `preppath/index/upload.py` | Copies the chunks of approved, cleared files to Qdrant Cloud, and removes any that are no longer allowed. |
| Topics | `preppath/topics/` | Gemini drafts topics and prerequisites; our code checks for loops, sets the study order (Kahn's method), tags chunks with the reranker, splits past papers into questions (checked against the paper's text and marks) and computes PYQ weights and coverage. |
| Lessons, practice, mock papers | `preppath/lessons/`, `practice/`, `mock/` | Gemini writes each item once from the topic's own chunks. Our code checks the citations and numbers, and recomputes every numerical answer with a restricted calculator (never Python's `eval`). A second Gemini call solves each mock question without the answers. |
| Publish | `scripts.* publish --write` | Writes only approved items to Supabase with the laptop's own secret key (`.env` only), and keeps a copy in `data/` for laptop mode. |
| One command | `scripts/pipeline.py`, `preppath/course_pipeline.py` | Fetch, review, index and upload in order. It stops for the review and goes on after a failure. |
| Backup | `scripts/backup.py` | `pg_dump` of every table and the logins to `data/backups/`. Restores are tested on an empty copy project. |

`data/` holds the course material, the reviews, the parses and the local index. It is never committed.

## The deployed app

`streamlit_app.py` checks the login, then shows one page. It holds only the **publishable** Supabase key, the Qdrant Cloud key and the Gemini key (Streamlit secrets). Every database call runs as the logged-in student, so row-level security in Postgres decides what each student can read or write.

| Page | Code | Reads and writes |
|---|---|---|
| Login | `app/login_page.py`, `preppath/auth/` | Supabase Auth. An IITK-only sign-up hook (`0001_phase4.sql`), email codes through Gmail SMTP, a PrepPath password, and per-username attempt limits. |
| Today's plan | `app/plan_page.py`, `preppath/practice/planner.py` | Exam date and hours, the diagnostic, and a day-by-day plan from mastery, PYQ weights and prerequisites. |
| Learn | `app/topics_page.py`, `app/lesson_view.py` | Topics in study order, PYQ weights, coverage, lessons and past-paper questions. |
| Practice | `app/practice_page.py`, `app/mock_page.py` | Questions with a hint ladder, marked by our code. Timed mock papers: the database records the start time, and our code marks them and updates mastery. |
| Ask | `app/chat_page.py`, `preppath/chat/` | The doubt chat (below). |
| Admin | `app/admin_page.py` | For admins only (`0007`): reported answers, error log, monitoring (`0008`), published content. |

### Ask, step by step

1. **Rewrite** (`chat.py`): Gemini turns a follow-up into a standalone question using the last 4 messages. It also says whether the student only wants the last answer explained again.
2. **Search** (`search.py`): only the student's course in Qdrant Cloud. Dense and BM25 results are merged by our reciprocal rank fusion (`preppath/index/fusion.py`), then re-ordered by a cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`). The 8 best chunks are kept.
3. **Context**: the previous answer and up to 4 of its pages, the conversation before it (the last three questions and answers), plus the course facts built from the published topics and past-paper questions (`facts.py`). Error replies are left out, so the thread goes on from the last real answer. A request to explain the last answer again uses only its pages; one asking for an example also searches, so a solved example from the course can be used.
4. **Tools, if needed** (agentic Ask, `chat.py`, `tools.py`, on since 2026-12-05): before answering, Gemini may ask our code to search the course again (`search_course`, the student's course only, new passages numbered after the others), to work out arithmetic (`calculate`, our restricted calculator, never run as code) or to list a topic's past-paper questions (`past_papers`). Our code runs each call and gives the result back, for at most 3 tool turns; the turn after that has no tools and must answer. Each tool used becomes a step in the grey "Steps: …" line under the answer. A question that needs no tool costs no extra call.
5. **Answer** (`prompt.py`, `llm.py`): Gemini answers from the passages first and cites them. A paragraph marked "Beyond your course material" covers what they leave out, a labelled general answer is given when they don't cover the question at all, and off-topic requests and graded work are declined. Worked examples are carried to the final number. The answer streams to the page; if Gemini is busy (503 or 500) before any text is shown, it is asked once more.
6. **Check** (`citations.py`, `chat.py`): citations to passages that were not given are removed. An answer with no valid citation is shown as a general answer, never as one from the material. Pages read by OCR carry a "check the original page" note.
7. **Suggested next questions** (`chat.py`, `split_follow_ups`): the same Gemini call ends the answer with up to 3 questions the student might ask next. They are taken off the answer and shown as buttons under it; the first is also the grey hint in the empty question box, which Tab fills in, ready for Enter. Clicking one asks it like a typed question.

The daily cap (30 questions) is counted in the database. Each chat is saved for its student after every answer (`conversations`, 0009; `preppath/chat/history.py` turns the page's messages into JSON and back, keeping the page text only for the last answer, which a follow-up needs) and listed in the side panel, newest first, to open again, carry on or delete. A student's report keeps the question, the reply and its sources.

## Data in Supabase

| Table | Written by | Read by |
|---|---|---|
| `topics`, `questions`, `lessons`, `mock_papers` | the laptop (secret key) | signed-in students (read-only) |
| `students`, `study_settings`, `mastery`, `attempts`, `lesson_reads`, `mock_attempts`, `conversations` (saved Ask chats) | each student, own rows only | that student only |
| `usage` (daily cap and monitoring), `reports`, `errors` | each student, through database functions | admins (`admins`, `is_admin()`) |

The migrations are `supabase/migrations/0001` to `0009`; `scripts.check_supabase` checks the protection with two test accounts.

## Our own code, by design

The specification ([PROJECT.md](PROJECT.md)) asks for these to be our own readable code, with no LangChain or LlamaIndex: chunking (`index/chunker.py`), fusion (`index/fusion.py`), citations and the answer policy (`chat/citations.py`, `chat/chat.py`), the agent loop and its tools (`chat/chat.py`, `chat/tools.py`), the planner and mastery (`practice/planner.py`, `practice/mastery.py`). So are the topic loop check and study order, the PYQ weights, the restricted calculator (`practice/calc.py`) and mock marking (`mock/marking.py`). Model names, thresholds and limits are all in `preppath/config.py`.

## Tests and CI

`tests/` covers every module: about 830 tests, including `tests/test_end_to_end.py`, which runs the whole student flow logged in and in laptop mode with stand-in services. GitHub Actions (`.github/workflows/tests.yml`) runs them on every push, with no secrets and no Docling models (`requirements-ci.txt`).
