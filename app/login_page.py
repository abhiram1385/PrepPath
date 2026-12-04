"""Login, sign-up and the privacy notice (Phase 4).

Sign-up and "forgot password" are the same steps: a code sent to
<username>@iitk.ac.in, then a new PrepPath password.
"""

import streamlit as st

from preppath import config
from preppath.auth.accounts import (AuthError, User, check_code, check_password,
                                    email_for, username_from)
from preppath.auth.limits import Limits, SessionClock, wait_text

DOMAIN = "@" + config.ALLOWED_EMAIL_DOMAIN


def show(accounts, limits: Limits, llm_on: bool) -> None:
    st.title("PrepPath")
    st.caption("Exam preparation from your course's own material. A student project, "
               "not an official IIT Kanpur service.")
    log_in, get_code, privacy = st.tabs(["Log in", "New account or forgot password", "Privacy"])
    with log_in:
        _log_in(accounts, limits)
    with get_code:
        _code_steps(accounts, limits)
    with privacy:
        privacy_notice(llm_on)


def _log_in(accounts, limits: Limits) -> None:
    with st.form("log_in"):
        typed = st.text_input("IITK username", placeholder=f"the part before {DOMAIN}")
        password = st.text_input("PrepPath password", type="password")
        submitted = st.form_submit_button("Log in")
    if not submitted:
        return
    try:
        username = username_from(typed)
        _check_wait(limits.failures, username)
        try:
            user = accounts.sign_in(email_for(username), password)
        except AuthError:
            limits.failures.record(username)
            raise
    except AuthError as error:
        st.error(str(error))
        return
    limits.failures.clear(username)
    start_session(user)
    st.rerun()


def _code_steps(accounts, limits: Limits) -> None:
    st.write(f"We email a code to your IITK address ({DOMAIN}). Then you choose a "
             "PrepPath password.")
    st.warning("Do not use your IITK password here. Choose a different password.")
    email = st.session_state.get("code_email")
    if not email:
        with st.form("send_code"):
            typed = st.text_input("IITK username", placeholder=f"the part before {DOMAIN}",
                                  key="code_username")
            submitted = st.form_submit_button("Email me a code")
        if submitted:
            try:
                username = username_from(typed)
                _check_wait(limits.emails, username)
                limits.emails.record(username)
                accounts.send_code(email_for(username))
            except AuthError as error:
                st.error(str(error))
                return
            st.session_state["code_email"] = email_for(username)
            st.rerun()
        return

    st.success(f"Code sent to {email}. Check your IITK mail, including spam.")
    username = email.split("@", 1)[0]
    with st.form("use_code"):
        code = st.text_input("Code from the email")
        password = st.text_input("New PrepPath password", type="password",
                                 help=f"At least {config.MIN_PASSWORD_LENGTH} characters.")
        repeat = st.text_input("New password again", type="password")
        submitted = st.form_submit_button("Set password and log in")
    if st.button("Use a different username"):
        st.session_state.pop("code_email", None)
        st.rerun()
    if not submitted:
        return
    try:
        code = check_code(code)
        check_password(password, username)
        if password != repeat:
            raise AuthError("The two passwords are different.")
        _check_wait(limits.failures, username)
        try:
            user = accounts.verify_code(email, code)
        except AuthError:
            limits.failures.record(username)
            raise
        accounts.set_password(password)
    except AuthError as error:
        st.error(str(error))
        return
    limits.failures.clear(username)
    st.session_state.pop("code_email", None)
    start_session(user)
    st.rerun()


def _check_wait(limiter, username: str) -> None:
    seconds = limiter.wait_seconds(username)
    if seconds:
        raise AuthError(wait_text(seconds))


def start_session(user: User) -> None:
    st.session_state["user"] = user
    st.session_state["clock"] = SessionClock()
    st.session_state["new_login"] = True


def end_session(accounts, reason: str | None = None) -> None:
    accounts.sign_out()
    # Everything of this student's that the browser session holds, saved chats included.
    for key in ("user", "clock", "messages", "pending", "new_login", "usage", "admin",
                "chat_ids", "chat_list", "chat_notice", "ask_course"):
        st.session_state.pop(key, None)
    if reason:
        st.session_state["logged_out_reason"] = reason


def signed_in_user(accounts) -> User | None:
    """The logged-in student, or None after logout, expiry or a lost session."""
    user, clock = st.session_state.get("user"), st.session_state.get("clock")
    if user is None or clock is None:
        return None
    if clock.expired():
        end_session(accounts, "You were logged out after a quiet hour or a long day. "
                              "Log in again.")
        return None
    if accounts.current_user() is None:
        end_session(accounts, "Your login ended. Log in again.")
        return None
    clock.touch()
    return user


def privacy_notice(llm_on: bool) -> None:
    ai = (
        "Your question, your last few messages and the matching course passages are "
        "sent to Google's Gemini API (free tier) to write the answer. On the free tier "
        "Google may use them to improve its products, so do not type personal "
        "information into questions."
        if llm_on else
        "AI answers are switched off for now, so nothing is sent to an AI provider. "
        "When they are switched on, your question, your last few messages and the "
        "matching course passages will be sent to Google's Gemini API (free tier), where "
        "Google may use them to improve its products. This notice will say so."
    )
    st.markdown(
        "**What PrepPath stores** (in Supabase, a database service, on servers in "
        f"{config.DATA_LOCATION})\n\n"
        f"- Your IITK email address ({DOMAIN}) and your account. Supabase keeps your "
        "PrepPath password in hashed form; PrepPath itself never stores or logs it.\n"
        "- How many questions you asked each day, for the daily limit "
        f"({config.DAILY_MESSAGE_CAP} a day).\n"
        "- Your study data: your exam date and daily hours, your mastery of each topic, "
        "which lessons you marked as studied, and the result of each practice answer "
        "(right, partly or not, and how many hints you opened; not what you typed), and your "
        "mock papers: when you started, the options and numbers you gave, your self-marks and "
        "your marks (not your written answers). The plan, the marking and mastery are worked "
        "out by PrepPath's own code, not by AI.\n"
        "- Your Ask chats: your questions, the replies and the pages they cite, so you can "
        "open them again from the side panel after you log in again. Only you can see them in "
        "PrepPath (admins cannot); they stay until you delete one (its ⋮ menu, then Delete).\n"
        "- Reports you choose to send: the question, the reply, its sources and your note. "
        "PrepPath's admins read them to fix the problem; the Admin page does not show who sent them.\n"
        "- Errors the app met while serving you: the kind of error, never your question "
        "(read by the admins).\n"
        "- The admins also see how many accounts there are and how many questions were asked "
        "each day, as totals only.\n\n"
        "**Login codes** are emailed to you from a Gmail account run by PrepPath, so "
        "Google handles that email like any other.\n\n"
        f"**AI provider:** {ai}\n\n"
        "**Never** enter your IITK password in PrepPath. PrepPath never asks for it.\n\n"
        "PrepPath is a student project, not an official IIT Kanpur service. To delete "
        "your account and data, ask the person who shared PrepPath with you."
    )
