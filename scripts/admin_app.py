"""The laptop admin app (Phase 9): every review page in one place.

    python -m streamlit run scripts/admin_app.py

Files: approve documents and correct their labels (review), blind hand labels,
the chunks of any parsed file, and typed transcripts of handwritten pages. Course content: topics and PYQ tags, lessons,
practice questions and hints, mock papers. Evaluation: checking the
question files of the chat evaluation. Each page is the same review page as
before (each can still be run on its own); this app only puts them under one
sidebar. It runs on the laptop because it reads the course files and the laptop
data folders; reported answers and monitoring are on the deployed app's Admin page.
"""

import streamlit as st

PAGES = {
    "Files": [
        ("review_app.py", "Approve files and correct labels"),
        ("label_app.py", "Hand labels (blind)"),
        ("chunks_app.py", "Chunks of a parsed file"),
        ("transcripts_app.py", "Typed transcripts of handwriting"),
    ],
    "Course content": [
        ("topics_app.py", "Topics and PYQ tags"),
        ("lessons_app.py", "Lessons"),
        ("practice_app.py", "Practice questions and hints"),
        ("mock_app.py", "Mock papers"),
    ],
    "Evaluation": [
        ("eval_check_app.py", "Evaluation questions"),
    ],
}


def main() -> None:
    st.set_page_config(page_title="PrepPath admin", layout="wide")
    page = st.navigation({group: [st.Page(path, title=title) for path, title in pages]
                          for group, pages in PAGES.items()})
    page.run()


if __name__ == "__main__":
    main()
