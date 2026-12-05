"""Model names, thresholds and limits for PrepPath.

Secrets are never written here. They come from environment variables, which
load_env() fills from a local .env file (see .env.example).
"""

import os
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"  # downloaded material and student data; ignored by Git
ENV_FILE = ROOT / ".env"

# Models. Names checked against official docs on 2026-12-01 (see docs/plan.md).
LLM_MODEL = "gemini-3.5-flash-lite"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"  # same model for indexing and queries
EMBEDDING_SIZE = 384
SPARSE_MODEL = "Qdrant/bm25"  # the Qdrant collection must apply the IDF modifier
RERANKER_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"

# Local ingestion files. All are under data/, which Git ignores.
COURSES_FILE = DATA_DIR / "courses.local.json"
INGEST_DB = DATA_DIR / "ingest.db"
RAW_DIR = DATA_DIR / "raw"  # downloaded files
TEXT_CACHE_DIR = DATA_DIR / "text"  # extracted text, keyed by file hash
REVIEW_DIR = DATA_DIR / "review"  # review CSVs the owner edits
LABELS_DIR = DATA_DIR / "labels"  # hand labels for measuring accuracy
REPORTS_DIR = DATA_DIR / "reports"
PIPELINE_DIR = DATA_DIR / "pipeline"  # Phase 9: where scripts.pipeline remembers each course's last run

# Google Drive. Facts checked on 2026-12-01 (see docs/plan.md).
DRIVE_SCOPES = ("https://www.googleapis.com/auth/drive.readonly",)
DRIVE_TOKEN_FILE = ROOT / "secrets" / "drive_token.json"
DRIVE_PAGE_SIZE = 1000  # API maximum for files.list
DRIVE_RETRIES = 5  # retries with exponential backoff on rate limits and 5xx
DRIVE_CHUNK_BYTES = 8 * 1024 * 1024
DRIVE_MAX_FILE_BYTES = 500 * 1024 * 1024  # larger files are reported, not fetched
# Google-native types that are exported: MIME type -> (export type, extension).
# Drive limits an export to 10 MB.
DRIVE_EXPORTS = {
    "application/vnd.google-apps.document": ("application/pdf", ".pdf"),
    "application/vnd.google-apps.presentation": ("application/pdf", ".pdf"),
}

# Text reading, duplicates and classification. Starting values, not yet tuned.
SCAN_MIN_CHARS_PER_PAGE = 50  # a page with images and less text counts as scanned
SCAN_PAGE_FRACTION = 0.5  # a file is a scan if more than this share of pages is
SCAN_MIN_DRAWINGS = 50  # this many drawn lines may be handwriting from a tablet
BOOK_PAGES = 150  # a file this long with no better clue is probably a book
FALLBACK_MAX_PAGES = 50  # longer files might be textbooks: never sent to an LLM
HEADING_CHARS = 600  # how much of the first page counts as its heading
SHINGLE_WORDS = 5  # words per shingle for text similarity
NEAR_DUPLICATE_SIMILARITY = 0.8  # Jaccard similarity that flags a near-duplicate
NEAR_DUPLICATE_MIN_SHINGLES = 20  # shorter texts are not compared
CLASSIFY_PAGES = 3  # first pages read by the classification rules
CLASSIFY_MIN_CONFIDENCE = 0.6  # below this a label counts as unsure
LABEL_TARGET = 100  # hand-labelled files wanted (all files if fewer)
MIN_PAST_PAPERS = 3  # fewer years of papers than this is reported as weak
# Saving the review CSV or a parse cache: Windows can hold a new file briefly
# (virus scan), so the swap is retried, waiting 0.2 s, 0.4 s ... between tries.
FILE_REPLACE_ATTEMPTS = 5
FILE_REPLACE_WAIT = 0.2

# Parsing (Phase 2). Runs on the laptop only. Checked on 2026-12-02.
PARSED_DIR = DATA_DIR / "parsed"  # parsed pages, keyed by file hash
PARSER_VERSION = 2  # raise this to re-parse every file after changing the options
TRANSCRIPTS_DIR = DATA_DIR / "transcripts"  # typed handwritten pages, keyed by file hash
# Version 2: files that are mostly scans or tablet handwriting (SCAN_PAGE_FRACTION
# above) are read by RapidOCR on page images, because Docling kept no text for
# handwritten maths.
OCR_RENDER_ZOOM = 2.0  # page image scale for OCR (2 = 144 dpi)
OCR_LANGUAGES = ("en",)  # Docling's RapidOCR defaults to Chinese and English
# Formula reading takes over 10 minutes a page on this laptop's CPU, so it is off.
FORMULA_ENRICHMENT = False
# Parse quality per page. Starting values, checked by eye on CE 361.
QUALITY_MIN_CHARS = 80  # less text than this on a page counts as "little text"
QUALITY_MIN_WORD_SHARE = 0.6  # share of tokens that must look like real words
QUALITY_MAX_ODD_SHARE = 0.02  # share of characters outside normal Latin text

# Chunking (Phase 2). bge-small reads at most 512 tokens, about 1,500 characters.
CHUNKER_VERSION = 2  # 2: page quality flags changed, so every chunk's payload is rewritten
CHUNK_MAX_CHARS = 1500
CHUNK_MIN_CHARS = 200  # a smaller piece joins its neighbour on the same page

# Search index (Phase 2). Local Qdrant first; the cloud only with permission.
QDRANT_LOCAL_DIR = DATA_DIR / "qdrant"
QDRANT_CLOUD_TIMEOUT = 30  # seconds per request to Qdrant Cloud
UPLOAD_BATCH = 64  # points per request when copying the index to Qdrant Cloud
COLLECTION = "preppath_chunks"  # the model names are added, so each pair has its own
DENSE_VECTOR = "dense"
SPARSE_VECTOR = "bm25"
EMBED_BATCH = 32
MODELS_DIR = DATA_DIR / "models"  # downloaded embedding models (FastEmbed cache)
SEARCH_LIMIT = 10  # results per search when checking or comparing

# Model comparison (Phase 2, step 8). All fit the host's memory (FastEmbed sizes,
# checked 2026-12-02). The first entry of each list is the current choice.
DENSE_CANDIDATES = (
    EMBEDDING_MODEL,
    "snowflake/snowflake-arctic-embed-s",
    "ibm-granite/granite-embedding-small-english-r2",
    "nomic-ai/nomic-embed-text-v1.5-Q",
    "BAAI/bge-base-en-v1.5",
)
SPARSE_CANDIDATES = (SPARSE_MODEL, "Qdrant/minicoil-v1", "prithivida/Splade_PP_en_v1")
EVAL_DIR = DATA_DIR / "eval"  # the owner's test questions (course material: not in Git)
# The comparison indexes into its own Qdrant folder, never QDRANT_LOCAL_DIR.
EVAL_QDRANT_DIR = EVAL_DIR / "qdrant"
# Prefixes (query, passage) that a model card asks for; FastEmbed 0.9.1 adds none
# itself for dense models. Checked on the Hugging Face model cards, 2026-12-02:
# nomic requires both; arctic-embed-s uses this query prefix only; granite r2 uses
# none. bge-small-en-v1.5 works without one, and the current index uses none.
DENSE_PREFIXES = {
    "snowflake/snowflake-arctic-embed-s": (
        "Represent this sentence for searching relevant passages: ",
        "",
    ),
    "nomic-ai/nomic-embed-text-v1.5-Q": ("search_query: ", "search_document: "),
}
# Reciprocal rank fusion (our own code): score = sum of 1 / (RRF_K + rank), rank
# from 1. 60 is the value of the original RRF paper (Cormack et al., 2009) and the
# one Qdrant's hybrid-query examples set; Qdrant's own default is 2, with ranks
# counted from 0 (docs checked 2026-12-02).
RRF_K = 60
FUSION_PREFETCH = 30  # results taken from each search before fusing them
REPORT_ERROR_CHARS = 200  # a failed model's error is cut to this length in reports

# Doubt chat (Phase 3).
# The owner allowed Gemini on 2026-12-02 without waiting for the instructors'
# written permission (see docs/evidence.md). On the free tier Google may use
# inputs to improve its products; the privacy notice says so. Answers start only
# when GEMINI_API_KEY is set; without it, or with this False, the chat shows the
# best-matching pages instead of a generated answer.
LLM_ALLOWED = True
LLM_TEMPERATURE = 0.2
LLM_MAX_OUTPUT_TOKENS = 1024
# A busy model (Gemini's 503 "overloaded", or a 500) is asked again this many times,
# after this many seconds, if no text has been shown yet.
LLM_RETRIES = 1
LLM_RETRY_SECONDS = 2.0
LLM_RETRY_CODES = (500, 503)
RERANK_CANDIDATES = 20  # fused results that the cross-encoder re-orders
ANSWER_PASSAGES = 5  # recall@k in the evaluation; pages shown under a general answer
# Passages the chat gives the LLM for a question (2026-12-04: more context so it
# answers like a tutor who has read the material), plus up to this many pages of the
# previous answer for a follow-up.
CHAT_PASSAGES = 8
CHAT_PREVIOUS_PASSAGES = 4
CHAT_HISTORY_TURNS = 4  # earlier messages used to rewrite a follow-up question
# Earlier messages the answer itself is given (2026-12-04: the last three questions
# and answers), each cut to this many characters. Error replies are left out.
CHAT_ANSWER_HISTORY_TURNS = 6
CHAT_HISTORY_CHARS = 1500
# "Give an example of that": the previous answer's pages plus up to this many pages
# found by a search, so a solved example from the course can be used.
CHAT_EXAMPLE_PASSAGES = 4
# Suggested follow-up questions shown as buttons under an answer (2026-12-04, owner's
# request): at most this many, each at most this many characters.
CHAT_FOLLOW_UPS = 3
CHAT_FOLLOW_UP_CHARS = 100
CHAT_STARTER_TOPIC_CHARS = 45  # a topic name inside a conversation starter (new chat on Ask)

# Saved Ask chats (2026-12-05, owner's request; supabase/migrations/0009_chat_history.sql).
CHAT_LIST_ROWS = 30  # chats listed in the side panel, newest first
CHAT_TITLE_CHARS = 60  # a chat's title: the start of its first question
CHAT_SAVED_MESSAGES = 120  # a longer chat keeps only its last messages
CHAT_MAX_SAVED = 500  # chats per student; the database refuses more (0009 holds the same number)
# Without an LLM, a message this short that says "it", "this", "and"... is taken
# as a follow-up and searched together with the student's previous question.
FOLLOW_UP_MAX_WORDS = 12
MAX_QUESTION_CHARS = 1000
# Refusal: answer only if the best passage scores at least this much. The score
# is the cross-encoder's for "hybrid+rerank", else the best dense cosine
# similarity. Tuned by scripts.evaluate_chat on the tune half of the CE 361
# draft questions (2026-12-02); re-tune after the owner checks the questions.
REFUSAL_THRESHOLDS = {"dense": 0.782, "hybrid": 0.781, "hybrid+rerank": 0.885}
# Comparison with plain Gemini (Phase 9f, preppath/chat/baseline.py).
# A key point counts as covered when this share of its content words is in the answer.
KEY_POINT_WORD_SHARE = 0.6
BLIND_PAIRS = 10  # answer pairs the owner grades without knowing which system wrote which
COMPARE_RETRY_WAITS = (20, 60, 60, 120)  # seconds to wait when Gemini is busy (503) or rate-limited
# Numericals check (Phase 10b and 10f, preppath/chat/numericals.py): a pause between
# questions keeps under Gemini's per-minute limit; when the limit is hit anyway the
# question is asked again after each of these waits, then the run stops for the day.
EVAL_PAUSE_SECONDS = 5
EVAL_LIMIT_WAITS = (60, 120)
# Agentic Ask (Phase 10, preppath/chat/chat.py and tools.py). On since 2026-12-05 (owner,
# 10g, from the measures in docs/evaluation.md section 7). False is Ask exactly as before
# Phase 10: one line to switch it off if Gemini's free daily limit runs short.
AGENT_ENABLED = True
AGENT_MAX_STEPS = 3  # tool turns per answer; the turn after them must answer
AGENT_CALLS_PER_TURN = 4  # tool calls run from one turn; more get an error back
# What one tool call may give.
AGENT_SEARCH_PASSAGES = 4  # new passages from one search_course call
AGENT_QUERY_CHARS = 300  # a search query from Gemini is cut to this
AGENT_PAST_PAPERS = 8  # past-paper questions in one past_papers result, newest first
AGENT_PAST_PAPER_CHARS = 600  # each question's text is cut to this
AGENT_STEP_CHARS = 80  # one item of the steps line under the answer

# Login and deployment (Phase 4). Checked against Supabase docs on 2026-12-02.
ALLOWED_EMAIL_DOMAIN = "iitk.ac.in"  # also enforced by the sign-up hook in supabase/
USERNAME_PATTERN = r"[a-z0-9][a-z0-9._-]{0,63}"  # the part before @iitk.ac.in
LOGIN_CODE_DIGITS = (6, 10)  # Supabase setting "Email OTP length"; this project sends 8
DATA_LOCATION = "Tokyo, Japan"  # region of the Supabase project, shown in the privacy notice
MIN_PASSWORD_LENGTH = 10  # set the same minimum in Supabase (Auth > Providers > Email)
# Supabase's own session limits (time-box, inactivity) are paid features, so the
# app signs a student out itself.
SESSION_IDLE_MINUTES = 60
SESSION_MAX_HOURS = 12
# Our own limits on top of Supabase's per-IP ones. Every student reaches Supabase
# from the host's address, so its per-IP limits are shared by all of them.
FAILED_LOGIN_LIMIT = 5  # wrong passwords or codes per username...
FAILED_LOGIN_WINDOW_MINUTES = 15  # ...in this window, then that username waits
CODE_EMAIL_LIMIT = 3  # login code emails per username per hour
# Questions per student per day (India time). Enforced by the database: the
# same number is in supabase/migrations/0001_phase4.sql, and a test checks both.
DAILY_MESSAGE_CAP = 30
DAY_TIMEZONE = "Asia/Kolkata"
# Guest account (2026-12-06, owner's request): one account shared by visitors, logged
# in from the Guest tab with its details filled in, no code by email. The owner creates
# it in Supabase (guest@iitk.ac.in) and puts its password in the GUEST_PASSWORD secret;
# without that secret there is no Guest tab. Each browser's guest chats are kept apart
# by a random key the browser keeps and sends (0010_guest_chats.sql); the guests share the daily cap.
GUEST_USERNAME = "guest"
GUEST_PASSWORD_SETTING = "GUEST_PASSWORD"
GUEST_COOKIE = "preppath_guest"
GUEST_COOKIE_DAYS = 365
GUEST_KEY_PATTERN = r"[A-Za-z0-9_-]{22,64}"  # also checked by the database (0010)
SEARCH_CACHE_SECONDS = 24 * 3600  # identical searches reuse results for a day
SEARCH_CACHE_ENTRIES = 500
REPORT_NOTE_MAX_CHARS = 1000
ERROR_DETAIL_MAX_CHARS = 300  # error log entries never include the question text
ADMIN_ROWS = 200  # Phase 9: newest reports and errors on the Admin page
ADMIN_DAYS = 14  # days of daily totals on the Admin page
# Monitoring (Phase 9): each answer adds its model calls and times to the
# student's day. The same caps are in supabase/migrations/0008_phase9_monitoring.sql.
MONITOR_MAX_MS = 600000  # longer times are counted as this (10 minutes)
MONITOR_MAX_CALLS = 10  # model calls counted for one answer at most
# Error alerts by email (Phase 11). When an error is logged, the database decides
# whether an email is due (supabase/migrations/0011_alerts.sql, where the same
# numbers are written: anyone signed in may call it, so it takes no limits from
# the app). ALERTS_ENABLED = False switches the emails off.
ALERTS_ENABLED = True
ALERT_WINDOW_MINUTES = 15  # errors of one kind counted over this long
ALERT_ERROR_THRESHOLD = 5  # an email when a kind reaches this many in the window
ALERT_COOLDOWN_MINUTES = 60  # then nothing more for that kind for this long
ALERT_MAX_PER_DAY = 6  # emails a day at most, every kind and test together (India time)
ALERT_RESULT_MINUTES = 10  # an alert can be marked sent or failed only this soon after
ALERT_TEST_KIND = "test"  # the Admin page's "Send a test alert"
ALERT_ROWS = 30  # newest alerts on the Admin page
# Sent through Gmail's SMTP server with the account's app password (Google:
# smtp.gmail.com, port 465 with SSL; app passwords need 2-Step Verification).
ALERT_SMTP_HOST = "smtp.gmail.com"
ALERT_SMTP_PORT = 465
ALERT_SMTP_TIMEOUT_SECONDS = 10  # a slow server holds up that one page at most this long
NO_LOGIN_SETTING = "PREPPATH_NO_LOGIN"  # laptop mode: alerts are printed, never sent
BACKUP_DIR = DATA_DIR / "backups"  # database backups (student data: never in Git)
BACKUP_TIMEOUT_SECONDS = 1800  # one pg_dump or psql run

# Topics and past papers (Phase 5).
TOPICS_DIR = DATA_DIR / "topics"  # topic graphs, one JSON file per course (course material: not in Git)
TOPIC_SOURCE_TYPES = ("slides", "lecture_notes")  # files whose headings outline the course
TOPIC_SYLLABUS_TYPES = ("handout",)  # files that hold the syllabus
TOPIC_SYLLABUS_MAX_CHARS = 6000  # of the newest handout's text, sent to the LLM
TOPIC_HEADINGS_PER_FILE = 30
TOPIC_COMMON_HEADING_SHARE = 0.3  # a heading in more files than this (e.g. the course title) is dropped
TOPIC_COUNT = (15, 40)  # how many topics the draft should have
TOPIC_DRAFT_MAX_OUTPUT_TOKENS = 16384  # a whole graph as JSON; the model's thinking may count too
# Chunk tagging: the cross-encoder scores each chunk against "topic name: description".
# Its scores are unbounded (not probabilities); topic descriptions score lower
# against slide text than questions do. Set on CE 361 (2026-12-03): with 0, 474 of
# 795 chunks had no topic although the best topic was mostly right; with -5, 204
# (mostly bare tables and title slides). To be checked on the owner's spot-check.
TOPIC_LECTURE_BONUS = 2.0  # added when the chunk's file is one of the topic's lecture files
TOPIC_TAG_MIN_SCORE = -5.0  # below this (after the bonus) a topic is not tagged
TOPIC_TAG_MARGIN = 1.5  # a second topic is tagged only if this close to the best one
TOPIC_TAG_MAX = 2  # topics per chunk at most
TOPIC_SPOT_CHECK_SIZE = 40  # chunks in the owner's spot-check sheet
# Past papers: the LLM splits each typed paper; our checks flag a question whose
# text is not in the paper (fewer than this share of its words found).
PAPER_TEXT_FOUND_SHARE = 0.9
PAPER_SPLIT_MAX_OUTPUT_TOKENS = 32768  # one paper with its worked solutions, as JSON
PAPER_SPLIT_WAITS = (20, 60)  # seconds before trying a paper again after a busy (503) reply
# PYQ weight: a topic's share of past-exam marks, blended toward an equal share
# as if this many more papers had spread their marks evenly. With 4 papers, K = 4
# gives the marks and the equal share half each; with 12 papers the marks get 3/4.
PYQ_BLEND_PAPERS = 4
# Coverage: a topic is "covered" with at least this many slide or lecture-note
# chunks the chat can cite; fewer (or only tutorials and papers) is "partial".
COVERAGE_COVERED_CHUNKS = 3

# --- Phase 6: lessons ---
LESSONS_DIR = DATA_DIR / "lessons"
# Passages per lesson: the best-matching slide and note chunks, then worked
# material (tutorials, solutions, past papers) for the solved example, within
# a character budget so the prompt stays well inside the model's input.
LESSON_TEACHING_PASSAGES = 24
LESSON_WORKED_PASSAGES = 4
LESSON_PASSAGE_CHARS = 30000
# Below this much passage text a topic gets no lesson ("not enough material"),
# so the model is never asked to fill a lesson from almost nothing.
LESSON_MIN_CHARS = 800
LESSON_MAX_OUTPUT_TOKENS = 16384  # one detailed lesson as JSON

# --- Phase 7: practice, mastery and the planner ---
PRACTICE_DIR = DATA_DIR / "practice"
# Laptop mode only: one local student's study data (never committed: data/ is ignored).
LAPTOP_STUDY_FILE = DATA_DIR / "laptop_study.json"
# A numerical answer counts as right within this relative error (2%), which
# allows for rounding in intermediate steps.
NUMERIC_TOLERANCE = 0.02
# Generated questions per topic: quick multiple-choice questions (the
# diagnostic uses one per topic) and practice questions.
PRACTICE_QUICK_QUESTIONS = 2
PRACTICE_QUESTIONS = 2
PRACTICE_MAX_OUTPUT_TOKENS = 16384
# Numbers a numerical's calculation may use without the question stating them:
# unit conversions (minutes, hours, days, cm, km2 in hectares and m2, years, mm per inch).
UNIT_FACTORS = (60, 100, 1000, 3600, 86400, 24, 365, 10000, 1_000_000, 25.4)
# A past-paper "solution" this short is an answer key ("TRUE", "602", "(c)"),
# which a hint must not give away.
ANSWER_KEY_CHARS = 40
# Mastery after a practice answer = MASTERY_OLD_WEIGHT x old + (1 - it) x score.
MASTERY_OLD_WEIGHT = 0.7
# An answer scoring below this is a failure (starts the prerequisite trace).
PASS_SCORE = 0.5
# Planner: study time per topic, from the minimum (fully mastered) to the
# maximum (mastery 0); the share of it spent on the lesson before practice.
TOPIC_MIN_MINUTES = 30
TOPIC_MAX_MINUTES = 180
LEARN_SHARE = 0.4
PLAN_MIN_TASK_MINUTES = 15  # a task is never split into a piece shorter than this

# --- Phase 8: mock papers ---
MOCK_DIR = DATA_DIR / "mock"
MOCK_EXAMS = ("midsem", "endsem")  # exams that get mock papers (the quiz does not)
# Fewer past papers of an exam than this: the mock paper and its results warn
# that its marks split rests on too little.
MOCK_MIN_PAPERS = 3
# A mock numerical worth at least this many marks is written with 2 parts, and
# at least the second value with 3 parts (the papers' long numericals have parts).
MOCK_PARTS_MARKS = (5, 8)
MOCK_MAX_OUTPUT_TOKENS = 32768  # one topic's mock questions as JSON
# Extra seconds after the time limit in which answers are still accepted, for a
# slow connection; after that the paper is marked with the saved answers.
MOCK_GRACE_SECONDS = 60
MOCK_TIMER_SECONDS = 20  # how often the countdown on the paper refreshes
# Laptop: seconds to wait before trying a Gemini call again after a busy reply (503)
# or the free per-minute limit (429); then it stops.
MOCK_RETRY_WAITS = (20, 60, 60, 120)

# Environment variables that each feature needs.
REQUIRED_SETTINGS = {
    "drive": ("GOOGLE_OAUTH_CLIENT_FILE",),
    "search": ("QDRANT_URL", "QDRANT_API_KEY"),
    "llm": ("GEMINI_API_KEY",),
    "database": ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY"),
    # Error alerts (Phase 11): the Gmail account and its app password, and the
    # address that gets the alerts (a setting, so no address is in the code).
    "alerts": ("ALERT_SMTP_USER", "ALERT_SMTP_PASSWORD", "ALERT_TO"),
    # Laptop only (scripts.topics publish): the secret key bypasses row-level
    # security. Never in the Streamlit secrets; the app never asks for it.
    "publish": ("SUPABASE_URL", "SUPABASE_SECRET_KEY"),
    # Laptop only (scripts.backup): database connection strings with the database
    # password. The copy is a second, empty project for testing restores.
    "backup": ("SUPABASE_DB_URL",),
    "restore": ("SUPABASE_DB_URL", "SUPABASE_COPY_DB_URL"),
}


class MissingSettingsError(RuntimeError):
    """A feature was used before its environment variables were set."""


def load_env(path: Path = ENV_FILE) -> None:
    """Copy values from a .env file into the environment.

    Variables that are already set win over the file.
    """
    if not path.exists():
        return
    from dotenv import load_dotenv  # imported here so config works without it

    load_dotenv(path, override=False)


def require_settings(
    feature: str, env: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Return the settings a feature needs, or name the ones that are missing."""
    env = os.environ if env is None else env
    values = {name: env.get(name, "").strip() for name in REQUIRED_SETTINGS[feature]}
    missing = [name for name, value in values.items() if not value]
    if missing:
        # Only names go into the message, so secrets cannot end up in a log.
        raise MissingSettingsError(
            f"Missing settings for {feature}: {', '.join(missing)}. "
            "Add them to .env (see docs/setup.md)."
        )
    return values
