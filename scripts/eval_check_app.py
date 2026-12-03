"""A page for checking the evaluation questions (laptop only, Phase 9f).

    .\\.venv\\Scripts\\python.exe -m streamlit run scripts/eval_check_app.py

Each question of data/eval/<course>_questions.csv and
<course>_answer_questions.csv is shown with the page it points to (the indexed
text and a picture of the page). The owner presses Correct, Fix (with a note)
or Drop; each press is written to the file at once (preppath/chat/question_check.py).
Questions in the owner's own words can be added at the bottom.

"Blind answer pairs" shows the sheet written by `scripts.evaluate_chat compare`:
two answers to each question, A and B, without saying which system wrote which
(preppath/chat/baseline.py). The owner grades each right, partly or wrong; the
grades are written to the sheet at once. Nothing is uploaded or sent anywhere
from this page.

Question and page text is data, so it is shown as plain text, never as Markdown.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # Streamlit runs this file directly
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from preppath import config  # noqa: E402
from preppath.chat import baseline  # noqa: E402
from preppath.chat import question_check as qc  # noqa: E402
from preppath.index.chunk_store import ChunkStore  # noqa: E402
from preppath.ingest.courses import load_courses  # noqa: E402
from preppath.ingest.pipeline import CourseFiles  # noqa: E402
from preppath.ingest.store import Store  # noqa: E402
from scripts import page_tools  # noqa: E402

KINDS = {qc.RETRIEVAL: "Retrieval questions (which page answers it)",
         qc.ANSWER: "Answer questions (answerable or not in the material)"}
MARKS = {"": "○", qc.OK: "✓", qc.FIX: "✎", qc.DROP: "✗"}
PAIRS = "Blind answer pairs (PrepPath or plain Gemini, not shown which)"
GRADE_NAMES = {"right": "Right", "partly": "Partly right", "wrong": "Wrong"}


@st.cache_data(show_spinner="Loading the indexed pages…")
def page_texts(course: str, database: str) -> dict[tuple[str, int], str]:
    """(Drive path, page) -> the indexed text of that page."""
    texts: dict[tuple[str, int], list[str]] = {}
    with ChunkStore(Path(database)) as store:
        for chunk in sorted(store.chunks(course), key=lambda c: (c.path, c.position)):
            texts.setdefault((chunk.path, chunk.page), []).append(chunk.text)
    return {key: "\n\n".join(parts) for key, parts in texts.items()}


def local_copies(course: str, database: Path) -> dict[str, str]:
    if not database.exists():
        return {}
    with Store(database) as store:
        return {d.path: d.local_path for d in store.documents(course) if d.local_path}


def places(row: dict) -> list[tuple[str, list[int]]]:
    """(file, pages) of the row's answer and its 'also' places; pages that are not numbers are left out."""
    found = []
    if row.get("file", "").strip():
        found.append((row["file"].strip(), _pages(row.get("pages", ""))))
    for part in (row.get("also") or "").split("|"):
        file, at, pages = part.rpartition("@")
        if at and file.strip():
            found.append((file.strip(), _pages(pages)))
    return found


def _pages(text: str) -> list[int]:
    return [int(p) for p in text.replace(",", ";").split(";") if p.strip().isdigit()]


def _save(path: Path, question: str, check: str, note_key: str | None = None) -> None:
    note = st.session_state.get(note_key, "") if note_key else ""
    try:
        qc.set_check(path, question, check, note)
    except qc.CheckFileError as error:
        st.session_state["message"] = ("error", str(error))
        return
    st.session_state["message"] = ("success", {qc.OK: "Saved: correct.", qc.FIX: "Saved: to fix.",
                                               qc.DROP: "Saved: dropped."}.get(check, "Saved."))
    st.session_state["position"] = st.session_state.get("position", 0) + 1


def main() -> None:
    st.set_page_config(page_title="PrepPath evaluation questions", layout="wide")
    st.title("Evaluation questions")
    st.caption("Check each question against the page it points to. Every button saves at once. "
               "Nothing is uploaded here.")
    courses = sorted(load_courses(config.COURSES_FILE))
    course = st.selectbox("Course", courses)
    kind = st.radio("Questions", [*KINDS, PAIRS], format_func=lambda k: KINDS.get(k, k), horizontal=True)
    if kind == PAIRS:
        _pairs(course)
        return
    path = qc.question_files(course)[kind]
    if not path.exists():
        st.info(f"No question file yet: {path}")
        return
    try:
        _, rows = qc.load_rows(path)
    except qc.CheckFileError as error:
        st.error(str(error))
        return
    count = qc.counts(rows)
    done = len(rows) - count[""]
    st.progress(done / len(rows) if rows else 1.0,
                text=f"{done} of {len(rows)} checked: {count[qc.OK]} correct, {count[qc.FIX]} to fix, "
                     f"{count[qc.DROP]} dropped")
    if "message" in st.session_state:
        level, text = st.session_state.pop("message")
        getattr(st, level)(text)

    only_open = st.toggle("Show only questions not checked yet", value=True)
    shown = [r for r in rows if not only_open or not qc.check_of(r)]
    if not shown:
        st.success("Every question in this file is checked.")
    else:
        position = min(st.session_state.get("position", 0), len(shown) - 1)
        labels = [f"{MARKS[qc.check_of(r)]} {r['question'][:110]}" for r in shown]
        index = st.selectbox("Question (○ not checked, ✓ correct, ✎ to fix, ✗ dropped)",
                             range(len(shown)), index=position, format_func=lambda i: labels[i])
        st.session_state["position"] = index
        _question(course, path, kind, shown[index])
    st.divider()
    _add_form(course, path, kind)


def _question(course: str, path: Path, kind: str, row: dict) -> None:
    files = CourseFiles(course, config.DATA_DIR)
    question = row["question"]
    st.subheader("Question")
    st.text(question)
    if kind == qc.ANSWER:
        answerable = row.get("answerable", "").strip().lower() == "yes"
        st.text(("Answerable from the material." if answerable else "NOT in the material: the chat "
                 "should refuse it.") + (f"  Kind: {row['kind']}" if row.get("kind") else ""))
        if answerable:
            st.caption("Key points of a good answer")
            st.text(row.get("key_points", ""))
    if row.get("notes"):
        st.caption(f"Draft note: {row['notes']}")
    if qc.check_of(row):
        st.caption(f"Your check so far: {qc.check_of(row)}"
                   + (f" ({row.get(qc.OWNER_NOTE)})" if row.get(qc.OWNER_NOTE) else ""))

    correct, drop = st.columns(2)
    correct.button("Correct: keep it", type="primary", width="stretch",
                   on_click=_save, args=(path, question, qc.OK))
    drop.button("Drop it", width="stretch", on_click=_save, args=(path, question, qc.DROP))
    note_key = f"note-{hash(question)}"
    st.text_input("Or say what to fix (Claude fixes it later)", key=note_key)
    st.button("Save as to fix", on_click=_save, args=(path, question, qc.FIX, note_key))

    found = places(row)
    if not found:
        return
    texts = page_texts(course, str(files.database)) if files.database.exists() else {}
    copies = local_copies(course, files.database)
    for file, pages in found:
        for page in pages or [None]:
            st.subheader(f"{file}, page {page}" if page else file)
            left, right = st.columns(2)
            with left:
                st.caption("Indexed text of the page")
                st.text(texts.get((file, page), "(no indexed text for this page: check the file and page)"))
            with right:
                st.caption("The page")
                local = copies.get(file)
                full = config.DATA_DIR / local if local else None
                image = (page_tools.page_image(str(full), page, full.stat().st_mtime)
                         if full and full.is_file() and page else None)
                if image:
                    st.image(image, width="stretch")
                else:
                    st.info("No picture of this page on the laptop.")


def _save_grades(sheet: Path, question: str, prefix: str) -> None:
    grade_a, grade_b = st.session_state.get(f"{prefix}-a"), st.session_state.get(f"{prefix}-b")
    if grade_a is None or grade_b is None:
        st.session_state["message"] = ("error", "Choose a grade for both answers first.")
        return
    try:
        baseline.save_blind_grade(sheet, question, grade_a, grade_b, st.session_state.get(f"{prefix}-n", ""))
    except (OSError, ValueError) as error:
        st.session_state["message"] = ("error", f"Not saved: {error} (if the sheet is open in Excel, close it).")
        return
    st.session_state["message"] = ("success", "Saved the grades.")
    st.session_state["pair"] = st.session_state.get("pair", 0) + 1


def _pairs(course: str) -> None:
    sheet = baseline.comparison_files(course, config.DATA_DIR)["sheet"]
    if not sheet.exists():
        st.info(f"No answer pairs yet. Run: python -m scripts.evaluate_chat compare --course {course}")
        return
    try:
        rows = baseline.read_blind(sheet)
    except OSError as error:
        st.error(f"Cannot read {sheet.name}: {error}")
        return
    graded = [r for r in rows if r.get("grade_a") in baseline.GRADES and r.get("grade_b") in baseline.GRADES]
    st.progress(len(graded) / len(rows) if rows else 1.0, text=f"{len(graded)} of {len(rows)} pairs graded")
    if "message" in st.session_state:
        level, text = st.session_state.pop("message")
        getattr(st, level)(text)
    if not rows:
        return
    st.caption("Grade the content against the course material and the key points. Citation marks "
               "and lists of sources were taken out, so the writer is not given away.")
    position = min(st.session_state.get("pair", 0), len(rows) - 1)
    labels = [("✓ " if r in graded else "○ ") + r["question"][:110] for r in rows]
    index = st.selectbox("Question (○ not graded, ✓ graded)", range(len(rows)), index=position,
                         format_func=lambda i: labels[i])
    st.session_state["pair"] = index
    row = rows[index]
    st.subheader("Question")
    st.text(row["question"])
    st.caption("Key points of a good answer")
    st.text(row.get("key_points", ""))
    prefix = f"pair-{hash(row['question'])}"
    columns = st.columns(2)
    for column, side in zip(columns, ("a", "b")):
        with column:
            st.subheader(f"Answer {side.upper()}")
            st.text(row.get(f"answer_{side}", ""))
            saved = row.get(f"grade_{side}", "")
            st.radio(f"Grade for answer {side.upper()}", list(baseline.GRADES), format_func=GRADE_NAMES.get,
                     index=list(baseline.GRADES).index(saved) if saved in baseline.GRADES else None,
                     key=f"{prefix}-{side}", horizontal=True)
    st.text_input("Note (optional)", value=row.get("notes", ""), key=f"{prefix}-n")
    st.button("Save the grades", type="primary", on_click=_save_grades, args=(sheet, row["question"], prefix))


def _add_form(course: str, path: Path, kind: str) -> None:
    st.subheader("Add a question in your own words")
    with st.form(f"add-{course}-{kind}", clear_on_submit=True):
        text = st.text_input("Question")
        answerable = (st.radio("Does the course material answer it?", ("yes", "no"), horizontal=True)
                      if kind == qc.ANSWER else "yes")
        file = st.text_input("File that answers it (the Drive path, as shown above; empty if not answered)")
        pages = st.text_input("Page or pages (like 4 or 4;5)")
        key_points = st.text_input("Key points of a good answer (separated by ;)") if kind == qc.ANSWER else ""
        if st.form_submit_button("Add the question"):
            values = {"question": text, "file": file, "pages": pages, "notes": qc.OWN_WORDS}
            if kind == qc.ANSWER:
                values.update(answerable=answerable, key_points=key_points, kind="own")
                if answerable == "no":
                    values.update(file="", pages="")
            else:
                values["source"] = "own"
            problem = ""
            if answerable == "yes" and not (file.strip() and _pages(pages)):
                problem = "An answerable question needs the file and its page numbers."
            try:
                if problem:
                    raise qc.CheckFileError(problem)
                qc.add_question(path, values)
                st.session_state["message"] = ("success", "Added and marked correct.")
                st.rerun()
            except qc.CheckFileError as error:
                st.error(str(error))


if __name__ == "__main__":
    main()
