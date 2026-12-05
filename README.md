# PrepPath

Pick your course and exam date. Get a study plan, lessons, answers and practice from your course's own material.

For IIT Kanpur students. The pilot course is CE 361, Engineering Hydrology.

## Status

Phase 0 (setup) is done. Phase 1 (Drive ingestion) is done for CE 361: 63 files fetched, hand-labelled and reviewed, 61 approved. Phase 2 (parsing, chunking and a local search index) is done: 712 pages in 795 chunks. Phase 3 (the doubt chat) is done: the app searches the course's pages and links each source page. Written answers come from Gemini (free tier), allowed by the owner on 2026-12-02, with a citation for every claim from the material; since 2026-12-04 a question the material does not cover gets a general answer clearly labelled "Not from your course material", and off-topic questions are declined. Phase 4 (login and deployment) is done: IITK-only login with a separate PrepPath password, each student's data protected by the database, a daily question cap and a report button. Supabase login and email work. The approved typed course material (690 chunks from 47 files) is in Qdrant Cloud, and the app runs on Streamlit Community Cloud for IITK accounts. Phase 5 (topics and past papers) is done: 21 reviewed CE 361 topics with prerequisites and a study order, 39 past-paper questions split from the typed papers, each topic's share of past-exam marks and how well the material covers it, shown on a read-only Topics page in the app ([docs/topics.md](docs/topics.md)). Phase 6 (lessons) is done: 20 CE 361 topics have a detailed lesson written from the course's own pages, every point citing its page, checked by our code and approved by the owner before students see it ([docs/lessons.md](docs/lessons.md)). Phase 7 (study plan and practice) is done: a diagnostic, a day-by-day plan from the exam date, daily hours, past-paper weights and prerequisites, and practice questions with a hint ladder, all marked and planned by our own code ([docs/practice.md](docs/practice.md)). Phase 8 (mock papers) is done: a timed mock midsem and endsem that follow the real papers' marks, parts, question types, time and negative marking, written by AI once, checked by our code and an independent solve, approved by the owner, then marked by our own code with results per topic that update the study plan ([docs/mock.md](docs/mock.md)). Progress is tracked in [docs/plan.md](docs/plan.md).

Phase 9 (complete and ship) is under way: an Admin page for admin accounts (reported answers, monitoring, published content), one laptop admin app for every review page, and one command that takes a course from its Drive folders to the cloud index, stopping for the owner's review and resuming after a failure (`scripts.pipeline`). An end-to-end test runs the whole student flow, and GitHub Actions runs every test on each push, with no secrets (`.github/workflows/tests.yml`). The Admin page shows model calls and answer times, and `scripts.backup` saves the database to the laptop and tests a restore on a copy (docs/deploy.md, section 15). Ask chats are saved for each student and listed in the side panel to open again or delete (`0009_chat_history.sql`, docs/deploy.md, section 14). Visitors can log in as a shared **guest** account from the Guest tab, with its details filled in; each guest browser sees only its own chats (`0010_guest_chats.sql`, docs/deploy.md, section 16). A new Ask chat opens with four conversation starters on the course's most-asked topics, and Ask stands out in the side panel as **Ask a doubt** (docs/chat.md). Phase 11 emails the owner when one kind of error repeats (5 in 15 minutes; at most one per kind an hour and 6 a day), decided by the database and sent through Gmail, with an Alerts list and a test button on the Admin page (`0011_alerts.sql`, docs/deploy.md, section 17).

Phase 10 (agentic Ask) is done: before answering, the AI may ask PrepPath to search the course again, work out numbers with PrepPath's own calculator, or look up past-paper questions, at most 3 times, and the steps are shown under the answer. Measured before and after on 89 practice numericals and the student-style conversations: as often right as before, at about two AI calls per answer instead of one; on since 2026-12-05 (`AGENT_ENABLED` in `preppath/config.py`; [docs/evaluation.md](docs/evaluation.md) section 7).

To fetch and review course material, see [docs/ingestion.md](docs/ingestion.md). To parse, index and inspect it, see [docs/indexing.md](docs/indexing.md). To use and evaluate the chat, see [docs/chat.md](docs/chat.md). The evaluation results are in [docs/evaluation.md](docs/evaluation.md). To set up login and deploy, see [docs/deploy.md](docs/deploy.md).

**To add a course**, follow [docs/add_course.md](docs/add_course.md). How the pieces fit together: [docs/architecture.md](docs/architecture.md). What it does not do yet: [docs/limitations.md](docs/limitations.md). A demo video script: [docs/demo.md](docs/demo.md); the demo itself is an annotated screenshot walkthrough and a short deck, built on the laptop by `data/demo/build_demo.py` (git-ignored, as they show course material).

## Setup

Follow [docs/setup.md](docs/setup.md). It needs Python 3.13.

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
| `preppath/` | Core code and `config.py` |
| `supabase/` | Database tables, data protection and sign-up rule (SQL) |
| `scripts/` | Commands run on the laptop |
| `tests/` | Tests (`test_end_to_end.py`: the whole student flow) |
| `.github/workflows/` | Tests on GitHub Actions |
| `docs/` | Specification, plan, guides, architecture, evaluation, limitations, demo script, evidence |
| `data/` | Course links and downloaded material (not committed) |

## Material and privacy

Course material, credentials and student data are never committed to this repository.
