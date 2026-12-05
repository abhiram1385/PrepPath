"""Login, sign-up and the privacy notice (Phase 4).

Sign-up and "forgot password" are the same steps: a code sent to
<username>@iitk.ac.in, then a new PrepPath password. Visitors log in on the Guest tab
with the shared guest account's details filled in (2026-12-06; preppath/auth/guest.py).
"""

import streamlit as st

from preppath import config
from preppath.auth import guest
from preppath.auth.accounts import (AuthError, User, check_code, check_password,
                                    email_for, username_from)
from preppath.auth.limits import Limits, SessionClock, wait_text

DOMAIN = "@" + config.ALLOWED_EMAIL_DOMAIN
GUEST_NOTE = ("The guest account is shared by every visitor. Your Ask chats are kept for this "
              "browser only, so other guests do not see them; the study plan, practice and mock "
              "results are shared by all guests. Do not type anything personal.")
GUEST_NO_CODE = "The guest account has no email. Use the Guest tab to log in."
GUEST_DOWN = "The guest account is not available right now. Try again later."


def show(accounts, limits: Limits, llm_on: bool) -> None:
    st.title("PrepPath")
    st.caption("Exam preparation from your course's own material. A student project, "
               "not an official IIT Kanpur service.")
    guest_password = guest.password()
    names = ["Log in", *(["Guest"] if guest_password else []), "New account or forgot password", "Privacy"]
    tabs = dict(zip(names, st.tabs(names)))
    log_in, get_code, privacy = tabs["Log in"], tabs["New account or forgot password"], tabs["Privacy"]
    with log_in:
        _log_in(accounts, limits)
    if guest_password:
        with tabs["Guest"]:
            _guest_log_in(accounts, guest_password)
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
        # The guest password is shown to everyone, so there is nothing to guess, and wrong
        # tries must not lock the visitors out.
        counted = not guest.is_guest(username)
        if counted:
            _check_wait(limits.failures, username)
        try:
            user = accounts.sign_in(email_for(username), password)
        except AuthError:
            if counted:
                limits.failures.record(username)
            raise
    except AuthError as error:
        st.error(str(error))
        return
    limits.failures.clear(username)
    start_session(user)
    st.rerun()


def _guest_log_in(accounts, password: str) -> None:
    st.write("Visiting PrepPath? Log in with the shared guest account; its details are filled in.")
    with st.form("guest_log_in"):
        st.text_input("Username", value=config.GUEST_USERNAME, disabled=True)
        st.text_input("Password", value=password, type="password", disabled=True)
        submitted = st.form_submit_button("Log in as guest")
    st.caption(GUEST_NOTE)
    if not submitted:
        return
    try:
        user = accounts.sign_in(email_for(config.GUEST_USERNAME), password)
    except AuthError:
        st.error(GUEST_DOWN)
        return
    start_session(user)
    st.rerun()


# Registered once per server process; mounted only while a guest's key is not yet known.
GUEST_KEY_READER = st.components.v2.component("preppath_guest_key", js=guest.BROWSER_KEY_JS)
GUEST_WAIT = "Opening the guest account…"


def guest_key() -> str | None:
    """This browser's guest key, or None until the browser has sent it (a moment after
    login; the app waits rather than show any guest chats). Kept for the browser session,
    logout included."""
    key = st.session_state.get("guest_key")
    if guest.valid_key(key):
        return key
    offered = st.session_state.setdefault("guest_offered", guest.new_key())
    key = browser_guest_key(offered)
    if guest.valid_key(key):
        st.session_state["guest_key"] = key
        return key
    return None


def browser_guest_key(offered: str) -> str | None:
    """The key the browser keeps: its own, or the offered one, which it then saves."""
    result = GUEST_KEY_READER(data=offered, key="guest_key_reader", on_guest_key_change=lambda: None)
    return getattr(result, "guest_key", None)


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
                if guest.is_guest(username):
                    raise AuthError(GUEST_NO_CODE)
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
        "- If you use the shared guest account: every visitor logs in as the same account, so "
        "the study data above is shared by all guests. Your Ask chats carry a random key kept "
        f"in this browser (its local storage and a cookie, for {config.GUEST_COOKIE_DAYS} days), and "
        "PrepPath shows each browser only its own; clearing this site's data starts a new, empty list.\n"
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
