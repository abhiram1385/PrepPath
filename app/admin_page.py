"""The Admin page on the deployed app (Phase 9), shown only to admin accounts.

Reported answers (read, mark handled with a note), monitoring (accounts,
questions asked per day, the error log, the alerts emailed about errors and a
test alert; Phase 11) and what is published for each course.
The database decides who may read these (0007_phase9_admin.sql); hiding the page
from students is only convenience. Reviewing documents, labels, topics, lessons
and questions stays on the laptop (scripts/admin_app.py), because the deployed
app never holds the course files.
"""

from collections import Counter
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from app.chat_page import plain
from preppath import alerts, config
from preppath.store import StoreError

REPORTS, MONITORING, CONTENT = "Reported answers", "Monitoring", "Published content"
SECTIONS = (REPORTS, MONITORING, CONTENT)
OPEN, HANDLED, ALL = "Open", "Handled", "All"


def main(store) -> None:
    st.header("Admin")
    st.caption("Only admin accounts see this page, and the database refuses these reads for anyone else. "
               "Documents, labels, topics, lessons and questions are reviewed on the laptop "
               "(scripts/admin_app.py).")
    section = st.radio("Section", SECTIONS, horizontal=True, key="admin_section")
    try:
        if section == REPORTS:
            reports(store)
        elif section == MONITORING:
            monitoring(store)
        else:
            content(store)
    except StoreError as error:
        st.error(str(error))


def local(text) -> str:
    """A database time as India time, e.g. '3 Dec 2026, 16:05'."""
    value = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    value = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo(config.DAY_TIMEZONE)).strftime("%d %b %Y, %H:%M").lstrip("0")


def reports(store) -> None:
    rows = store.admin_reports()
    waiting = [r for r in rows if not r.get("handled_at")]
    st.write(f"**{len(waiting)} open**, {len(rows) - len(waiting)} handled"
             + (f" (the newest {config.ADMIN_ROWS})" if len(rows) >= config.ADMIN_ROWS else "") + ".")
    show = st.radio("Show", (OPEN, HANDLED, ALL), horizontal=True, key="admin_reports_show")
    chosen = waiting if show == OPEN else [r for r in rows if r.get("handled_at")] if show == HANDLED else rows
    if not chosen:
        st.info("No open reports." if show == OPEN else "Nothing to show.")
    for row in chosen:
        mark = " · handled" if row.get("handled_at") else ""
        with st.expander(f"{local(row['created_at'])} · {row['course_code']} · {row['question'][:80]}{mark}"):
            st.markdown(f"**Question:** {plain(row['question'])}")
            st.markdown(f"**Reply:** {plain(row['reply'])}")
            if row.get("sources"):
                st.caption(f"Sources: {row['sources']}")
            st.markdown(f"**Student's note:** {plain(row['note']) if row.get('note') else '(none)'}")
            if row.get("handled_at"):
                st.success(f"Handled {local(row['handled_at'])}"
                           + (f": {row['handled_note']}" if row.get("handled_note") else "."))
                continue
            with st.form(key=f"handle_{row['id']}"):
                note = st.text_input("What was done (optional)", max_chars=config.REPORT_NOTE_MAX_CHARS,
                                     key=f"handle_note_{row['id']}")
                if st.form_submit_button("Mark handled"):
                    store.handle_report(row["id"], note)
                    st.rerun()


def monitoring(store) -> None:
    accounts = store.admin_students()
    usage = store.admin_usage(config.ADMIN_DAYS)
    errors = store.admin_errors()
    asked = sum(int(r["messages"]) for r in usage)
    answers = sum(int(r.get("answers") or 0) for r in usage)
    calls = sum(int(r.get("model_calls") or 0) for r in usage)
    first, second, third = st.columns(3)
    first.metric("Accounts", accounts)
    second.metric(f"Questions asked ({config.ADMIN_DAYS} days)", asked)
    third.metric("Errors logged" + (f" (newest {config.ADMIN_ROWS})" if len(errors) >= config.ADMIN_ROWS else ""),
                 len(errors))
    fourth, fifth, sixth = st.columns(3)
    fourth.metric(f"Model calls ({config.ADMIN_DAYS} days)", calls)
    fifth.metric("Average search time", seconds(average(usage, "avg_search_ms")))
    sixth.metric("Average answer time", seconds(average(usage, "avg_answer_ms")))
    st.subheader("Questions asked per day")
    if usage:
        st.table([{"Day": r["day"], "Students who asked": r["students"], "Questions": r["messages"],
                   "Answers": r.get("answers") or 0, "Model calls": r.get("model_calls") or 0,
                   "Search": seconds(r.get("avg_search_ms")), "Answer": seconds(r.get("avg_answer_ms"))}
                  for r in usage])
        st.caption("Search and Answer are average times per answer: finding the course passages, then "
                   "writing the reply. Model calls are Gemini requests (a follow-up question makes two). "
                   "Counted from the day migration 0008 was run.")
    else:
        st.caption(f"No questions in the last {config.ADMIN_DAYS} days.")
    st.subheader("Errors")
    if errors:
        by_kind = Counter(e["kind"] for e in errors)
        st.table([{"Kind": kind, "Count": count} for kind, count in by_kind.most_common()])
        st.caption("Newest first. The log never holds a student's question.")
        st.table([{"When": local(e["created_at"]), "Kind": e["kind"], "Detail": e.get("detail", "")}
                  for e in errors[:50]])
    else:
        st.caption("No errors logged.")
    alerts_section(store)


STATUS = {"due": "sending…", "sent": "emailed", "failed": "email failed"}
TEST_RESULTS = {
    alerts.SENT: ("success", "Test alert emailed. Check the inbox (and spam) of the ALERT_TO address."),
    alerts.FAILED: ("error", "The test alert could not be emailed. Check the ALERT_SMTP_USER, "
                             "ALERT_SMTP_PASSWORD and ALERT_TO secrets (docs/deploy.md, section 17)."),
}


def alerts_section(store) -> None:
    """Phase 11: the emails sent about errors, newest first, and a test button."""
    st.subheader("Alerts")
    on = "on" if config.ALERTS_ENABLED else "switched off (config.ALERTS_ENABLED)"
    st.caption(f"Alerts are {on}: an email when one kind of error happens {config.ALERT_ERROR_THRESHOLD} "
               f"times within {config.ALERT_WINDOW_MINUTES} minutes, then not again for that kind for "
               f"{config.ALERT_COOLDOWN_MINUTES} minutes; {config.ALERT_MAX_PER_DAY} a day at most, "
               "tests included.")
    if st.button("Send a test alert", key="admin_test_alert"):
        if not config.ALERTS_ENABLED:
            st.warning("Alerts are switched off, so nothing was sent.")
        else:
            alert = store.admin_test_alert()
            if alert is None:
                st.warning(f"Today's {config.ALERT_MAX_PER_DAY} alerts are used up; try again tomorrow.")
            else:
                level, text = TEST_RESULTS[alerts.deliver(alert, store.alert_result)]
                getattr(st, level)(text)
    rows = store.admin_alerts()
    if not rows:
        st.caption("No alerts yet.")
        return
    st.table([{"When": local(r["created_at"]), "Kind": r["kind"],
               "Errors": "—" if r["kind"] == config.ALERT_TEST_KIND else
               f"{r['error_count']} in {r['window_minutes']} min",
               "Email": STATUS.get(r.get("status"), r.get("status") or "")}
              for r in rows])


def average(usage: list[dict], column: str) -> float | None:
    """The average per answer over the days, weighted by each day's answers."""
    pairs = [(int(r.get("answers") or 0), r.get(column)) for r in usage if r.get(column) is not None]
    total = sum(n for n, _ in pairs)
    return sum(n * float(ms) for n, ms in pairs) / total if total else None


def seconds(ms) -> str:
    return "—" if ms is None else f"{float(ms) / 1000:.1f} s"


def content(store) -> None:
    topics = store.topics()
    courses = sorted({t["course_code"] for t in topics})
    if not courses:
        st.info("Nothing is published yet. Publish topics from the laptop first (docs/topics.md).")
        return
    table = []
    for code in courses:
        questions = store.questions(code)
        table.append({
            "Course": code,
            "Topics": sum(t["course_code"] == code for t in topics),
            "Lessons": len(store.lessons(code)),
            "Past-paper questions": sum(q.get("source", "pyq") == "pyq" for q in questions),
            "Generated questions": sum(q.get("source") == "generated" for q in questions),
            "Mock papers": len(store.mock_papers(code)),
        })
    st.table(table)
    st.caption("Only what the owner approved on the laptop is published; students see exactly this.")
