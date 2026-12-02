"""A Markdown summary of what a course's files contain and whether it is enough."""

from collections import Counter

from preppath import config
from preppath.ingest.models import (
    DOC_TYPES,
    DOWNLOADED,
    FAILED,
    FLAG_ARCHIVE,
    FLAG_UNREADABLE,
    PENDING,
    REMOVED,
    Analysis,
    Document,
    Label,
)
from preppath.ingest.review import current_analyses, one_per_content
from preppath.ingest.store import Store

EXAMS = ("midsem", "endsem", "quiz")
STATUSES = (DOWNLOADED, PENDING, FAILED, REMOVED)
NOT_CLASSIFIED = "not classified"


def code(text: str) -> str:
    """Show text from Drive or a document literally, on one line, in Markdown."""
    text = " ".join(str(text).split()).replace("`", "'").replace("|", "\\|")
    return f"`{text}`" if text else ""


def build_report(store: Store, course_code: str) -> str:
    """Only downloaded files count as present."""
    documents = store.documents(course_code)
    present = [d for d in documents if d.status == DOWNLOADED]
    analyses = current_analyses(store, course_code, present)
    labels = store.labels(course_code)

    # Identical copies count once. The most confident label among them is used,
    # because a copy in a well-named folder is easier to classify.
    copies: dict[str, list[Document]] = {}
    for document in present:
        copies.setdefault(document.sha256 or document.drive_id, []).append(document)
    distinct: list[tuple[Document, Label | None]] = []
    for document in one_per_content(present, analyses):
        group = copies[document.sha256 or document.drive_id]
        found = [labels[d.drive_id] for d in group if d.drive_id in labels]
        best = max(found, key=lambda label: label.confidence, default=None)
        distinct.append((document, best))

    lines = [
        f"# Data report: {course_code}",
        "",
        "Document types, exams and years come from rules that have not been tuned "
        "or checked against hand labels here. Treat the counts by type as estimates.",
        "",
        f"Downloaded files: {len(present)} ({len(distinct)} with distinct content).",
    ]
    lines += _types(documents, distinct, labels)
    lines += _papers(distinct)
    lines += _file_checks(present, analyses, copies)
    lines += _problems(store, course_code)
    lines += _enough(store, course_code, documents, distinct, analyses)
    return "\n".join(lines) + "\n"


def _table(headings: list[str], rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(headings) + " |", "|" + "---|" * len(headings)]
    return lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]


def _types(documents, distinct, labels) -> list[str]:
    def type_of(label: Label | None) -> str:
        return label.doc_type if label else NOT_CLASSIFIED

    by_status = Counter((type_of(labels.get(d.drive_id)), d.status) for d in documents)
    unique = Counter(type_of(label) for _, label in distinct)
    rows = []
    for doc_type in (*DOC_TYPES, NOT_CLASSIFIED):
        counts = [by_status[doc_type, status] for status in STATUSES]
        if any(counts):
            rows.append([doc_type, counts[0], unique[doc_type], *counts[1:]])
    totals = Counter(d.status for d in documents)
    rows.append(
        ["**total**", totals[DOWNLOADED], len(distinct)]
        + [totals[status] for status in STATUSES[1:]]
    )
    headings = ["Type", "Downloaded", "Distinct", "Pending", "Failed", "Removed"]
    note = "Distinct counts identical copies once, under their most confident label."
    return ["", "## Files by type and status", "", *_table(headings, rows), "", note]


def _paper_labels(distinct) -> list[Label]:
    """Question papers, and solutions to an exam or quiz."""
    return [
        label
        for _, label in distinct
        if label
        and (
            label.doc_type == "pyq"
            or (label.doc_type == "solution" and label.exam_type in EXAMS)
        )
    ]


def _papers(distinct) -> list[str]:
    counts = Counter(
        (label.exam_type, label.year or "unknown", label.doc_type)
        for label in _paper_labels(distinct)
    )
    keys = sorted({(exam, year) for exam, year, _ in counts})
    rows = [
        [exam, year, counts[exam, year, "pyq"], counts[exam, year, "solution"]]
        for exam, year in keys
    ]
    lines = ["", "## Past papers and solutions by exam and year", ""]
    if rows:
        headings = ["Exam", "Academic year from", "Question papers", "Solution files"]
        lines += _table(headings, rows)
        lines += ["", "These count files: one paper split into parts counts twice."]
    else:
        lines.append("None found.")

    solutions = [label for _, label in distinct if label]
    solutions = [label for label in solutions if label.doc_type == "solution"]
    coursework = sum(label.exam_type == "none" for label in solutions)
    unclear = sum(label.exam_type == "unknown" for label in solutions)
    lines += [
        "",
        f"Other solution files: {coursework} for coursework, {unclear} where the "
        "exam is not clear.",
    ]
    return lines


def _file_checks(present, analyses: dict[str, Analysis], copies) -> list[str]:
    path_of = {d.drive_id: d.path for d in present}
    checked = [(d, analyses[d.drive_id]) for d in present if d.drive_id in analyses]
    lines = []
    if len(checked) < len(present):
        lines += [
            "",
            f"**{len(present) - len(checked)} downloaded file(s) have no current "
            "content check, so the next four sections may be incomplete.**",
        ]

    scans = [code(d.path) for d, a in checked if a.is_scan]
    lines += ["", f"## Scans ({len(scans)})", ""]
    lines += [f"- {path}" for path in scans] or ["None detected."]

    groups = [group for group in copies.values() if len(group) > 1]
    lines += ["", f"## Exact duplicates ({len(groups)} group(s))", ""]
    for group in groups:
        lines.append("- Same content: " + ", ".join(code(d.path) for d in group))
    if not groups:
        lines.append("None.")

    # Each pair may be recorded on both files, so collect them as unordered pairs.
    hashes = {d.drive_id: d.sha256 for d in present}
    pairs = {}
    for document, analysis in checked:
        for other, similarity in analysis.near_duplicates:
            if other in hashes and hashes[other] != document.sha256:
                pairs[tuple(sorted((document.drive_id, other)))] = similarity
    lines += ["", f"## Near duplicates ({len(pairs)} pair(s))", ""]
    for (first, second), similarity in sorted(pairs.items()):
        lines.append(
            f"- {code(path_of[first])} and {code(path_of[second])} "
            f"(similarity {similarity:.2f})"
        )
    if not pairs:
        lines.append("None detected.")

    unreadable = [(d, a) for d, a in checked if not a.readable]
    lines += ["", f"## Unreadable files ({len(unreadable)})", ""]
    for document, analysis in unreadable:
        why = f": {code(analysis.error)}" if analysis.error else ""
        lines.append(f"- {code(document.path)}{why}")
    if not unreadable:
        lines.append("None detected.")

    # Unreadable files and archives are quality problems, listed above.
    other_flags = {FLAG_UNREADABLE, FLAG_ARCHIVE}
    flagged = [set(a.flags) - other_flags for _, a in checked]
    counts = Counter(flag for flags in flagged for flag in flags)
    archives = sum(FLAG_ARCHIVE in a.flags for _, a in checked)
    lines += ["", "## Privacy flags", ""]
    lines.append(
        f"Files with at least one privacy flag: {sum(bool(f) for f in flagged)} of "
        f"{len(checked)} checked."
    )
    if counts:
        lines += ["", *_table(["Flag", "Files"], sorted(counts.items()))]
    lines += [
        "",
        f"Archives that were not opened: {archives}. "
        "The checks are automatic and can miss things.",
    ]
    return lines


def _problems(store: Store, course_code: str) -> list[str]:
    problems = store.problems(course_code)
    lines = ["", f"## Crawl and download problems ({len(problems)})", ""]
    if not problems:
        return lines + ["None recorded."]
    counts = Counter(p.reason for p in problems)
    lines += _table(["Reason", "Count"], sorted(counts.items()))
    lines.append("")
    for problem in problems:
        detail = f" {code(problem.detail)}" if problem.detail else ""
        lines.append(f"- {code(problem.path)}: {problem.reason}{detail}")
    return lines


def _enough(store, course_code, documents, distinct, analyses) -> list[str]:
    """Plain statements about each planned feature."""
    lines = ["", "## Is this enough?", ""]
    unfinished = sum(d.status in (PENDING, FAILED) for d in documents)
    if unfinished or store.problems(course_code):
        lines.append(
            f"- **Incomplete data:** {unfinished} file(s) are pending or failed and "
            f"{len(store.problems(course_code))} problem(s) were recorded."
        )
    if not distinct:
        return lines + [
            "- **No downloaded files**, so none of the planned features has material."
        ]
    unlabelled = sum(label is None for _, label in distinct)
    if unlabelled:
        lines.append(
            f"- **{unlabelled} file(s) are not classified**, so the points below "
            "may understate what is there."
        )

    # Topic weights and mock papers. A solution file shows that a paper existed.
    papers = _paper_labels(distinct)
    years = sorted({label.year for label in papers if label.year})
    wanted = config.MIN_PAST_PAPERS
    if not papers:
        lines.append(
            "- **Topic weights and mock papers: not possible.** No past papers or "
            "exam solutions were found."
        )
    else:
        verdict = "weak" if len(years) < wanted else "enough years to start"
        listed = f" ({', '.join(years)})" if years else ""
        lines.append(
            f"- **Topic weights and mock papers: {verdict}.** Papers or solutions "
            f"cover {len(years)} known year(s){listed}; at least {wanted} are wanted."
        )
        for exam in ("midsem", "endsem"):
            found = {p.year for p in papers if p.exam_type == exam and p.year}
            note = " (weak)" if len(found) < wanted else ""
            lines.append(f"  - {exam}: {len(found)} known year(s){note}")
        undated = sum(not label.year for label in papers)
        if undated:
            lines.append(
                f"  - {undated} paper or solution file(s) have no year and are not "
                "counted in the years."
            )

        question_papers = {
            (p.exam_type, p.year) for p in papers if p.doc_type == "pyq"
        }
        if not question_papers:
            lines.append(
                "- **No unsolved question papers** were found, only solution files. "
                "Questions would have to be separated from their answers."
            )
        else:
            solved_only = sorted(
                {
                    (p.exam_type, p.year or "unknown year")
                    for p in papers
                    if (p.exam_type, p.year) not in question_papers
                }
            )
            if solved_only:
                named = ", ".join(f"{exam} {year}" for exam, year in solved_only)
                lines.append(f"- Only solutions, no question paper, for: {named}.")

    types = Counter(label.doc_type for _, label in distinct if label)
    teaching = types["lecture_notes"] + types["slides"]
    if teaching:
        lines.append(
            f"- Lessons and doubt answers: {teaching} lecture note or slide file(s) "
            "found. Whether they cover every topic has not been checked."
        )
    else:
        lines.append(
            "- **Lessons: weak.** No lecture notes or slides were found."
        )
    practice = types["tutorial"] + types["assignment"]
    if practice:
        lines.append(
            f"- Practice questions: {practice} tutorial or assignment file(s)."
        )
    else:
        lines.append(
            "- **Practice questions: weak.** No tutorials or assignments were found."
        )
    if not types["handout"]:
        lines.append(
            "- **No course handout or syllabus** found, which the topic list needs."
        )
    if types["book"]:
        lines.append(
            f"- {types['book']} book file(s) stay out of the index until permission "
            "is confirmed, so do not rely on them."
        )

    scans = sum(
        analyses[d.drive_id].is_scan for d, _ in distinct if d.drive_id in analyses
    )
    unchecked = sum(d.drive_id not in analyses for d, _ in distinct)
    if scans:
        lines.append(
            f"- **Scans need OCR:** {scans} distinct file(s) are scans, and their "
            "text cannot be used until OCR has run."
        )
    else:
        lines.append("- No scanned files were detected.")
    if unchecked:
        lines.append(f"  - {unchecked} file(s) have not been checked for scans.")
    return lines
