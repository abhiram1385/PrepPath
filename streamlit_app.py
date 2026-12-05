"""Entry point for the app: streamlit run streamlit_app.py

Students log in first (Phase 4). The app fails closed: without the Supabase
settings it shows a setup message instead of opening without login. On the
laptop only, PREPPATH_NO_LOGIN=1 in .env opens the app without login, with the
data last published from the laptop and one local student's study data.

Four pages (Phase 7): Today's plan, Learn, Practice and Ask (the doubt chat), and
for admin accounts an Admin page (Phase 9; the database checks who is an admin).
The side panel lists the student's saved Ask chats (0009_chat_history.sql). Visitors
share one guest account; each browser sees only its own guest chats (0010_guest_chats.sql).
"""

import os

import streamlit as st

from app import admin_page, chat_page, login_page, plan_page, practice_page, topics_page
from app.study import ADMIN, LEARN, PAGE_CAPTIONS, PAGE_LABELS, PAGES, PLAN, PRACTICE
from preppath import config

NO_LOGIN = "PREPPATH_NO_LOGIN"


def main() -> None:
    st.set_page_config(page_title="PrepPath")
    load_settings()
    if os.environ.get(NO_LOGIN, "").strip() == "1":
        st.caption("Login is off (laptop mode, PREPPATH_NO_LOGIN=1).")
        from preppath.practice.laptop import LaptopStore  # what was last published, plus local study data

        laptop = LaptopStore(config.TOPICS_DIR, config.LESSONS_DIR, config.PRACTICE_DIR, config.LAPTOP_STUDY_FILE,
                             config.MOCK_DIR)
        page = choose_page()
        with st.sidebar:
            chat_page.history_sidebar(laptop)  # saved chats in a local file under data/
        show(page, laptop, chat_store=None)
        return
    try:
        accounts = session_accounts()
    except config.MissingSettingsError as error:
        st.title("PrepPath")
        st.error(f"Login is not set up: {error} See docs/deploy.md.")
        return
    user = login_page.signed_in_user(accounts)
    if user is None:
        reason = st.session_state.pop("logged_out_reason", None)
        if reason:
            st.info(reason)
        login_page.show(accounts, shared_limits(), chat_page.llm_on())
        return

    from preppath.auth import guest
    from preppath.store import SupabaseStore

    visitor = guest.is_guest(user.username)
    with st.sidebar:
        key = login_page.guest_key() if visitor else None  # the browser sends a guest's key
    if visitor and key is None:  # never a guest store without its key: it would list all guests' chats
        st.caption(login_page.GUEST_WAIT)
        st.stop()
    store = SupabaseStore(accounts.client, guest_key=key)
    if st.session_state.pop("new_login", False):
        try:
            store.save_student(user.username)
        except Exception:  # the chat still works; the error is logged
            store.log_error("save_student", "could not save the student row")
    page = choose_page(PAGES + ((ADMIN,) if is_admin(store) else ()))
    with st.sidebar:
        st.write(f"Logged in as **{user.username}**")
        if visitor:
            st.caption(login_page.GUEST_NOTE)
        if st.button("Log out"):
            login_page.end_session(accounts)
            st.rerun()
        with st.expander("Privacy"):
            login_page.privacy_notice(chat_page.llm_on())
        chat_page.history_sidebar(store)  # the student's saved chats, newest first
    show(page, store, chat_store=store)


def show(page: str, store, chat_store) -> None:
    if page == ADMIN:
        admin_page.main(store)
    elif page == PLAN:
        plan_page.main(store)
    elif page == LEARN:
        topics_page.main(store, store, study=store)
    elif page == PRACTICE:
        practice_page.main(store)
    elif chat_store is None:  # laptop mode: the chat without the daily cap or reports
        chat_page.main(course_data=store, history=store)
    else:
        chat_page.main(chat_store, course_data=store, history=chat_store)


def choose_page(pages: tuple[str, ...] = PAGES) -> str:
    if st.session_state.get("page") not in pages:
        st.session_state["page"] = PLAN
    return st.sidebar.radio("Page", pages, key="page", format_func=lambda page: PAGE_LABELS.get(page, page),
                            captions=[PAGE_CAPTIONS.get(page, "") for page in pages])


def is_admin(store) -> bool:
    """Asked once per login; a failure counts as not an admin (students lose nothing)."""
    if "admin" not in st.session_state:
        try:
            st.session_state["admin"] = store.is_admin()
        except Exception:
            st.session_state["admin"] = False
    return st.session_state["admin"]


def load_settings() -> None:
    """.env on the laptop; Streamlit secrets on Community Cloud. Secrets are
    copied into the environment so the rest of the code reads one place."""
    config.load_env()
    try:
        secrets = dict(st.secrets)
    except Exception:  # no secrets file: normal on the laptop
        return
    for name, value in secrets.items():
        if isinstance(value, (str, int, float)) and name not in os.environ:
            os.environ[name] = str(value)


def session_accounts():
    """One Supabase client per browser session: it holds that student's tokens."""
    accounts = st.session_state.get("accounts")
    if accounts is None:
        from preppath.auth.accounts import SupabaseAccounts

        settings = config.require_settings("database")
        accounts = SupabaseAccounts.connect(settings["SUPABASE_URL"],
                                            settings["SUPABASE_PUBLISHABLE_KEY"])
        st.session_state["accounts"] = accounts
    return accounts


@st.cache_resource
def shared_limits():
    """Attempt counts shared by every session in this server process."""
    from preppath.auth.limits import Limits

    return Limits()


main()
