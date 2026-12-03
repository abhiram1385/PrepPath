"""Entry point for the app: streamlit run streamlit_app.py

Students log in first (Phase 4). The app fails closed: without the Supabase
settings it shows a setup message instead of opening without login. On the
laptop only, PREPPATH_NO_LOGIN=1 in .env opens the chat without login.
"""

import os

import streamlit as st

from app import chat_page, login_page, topics_page
from preppath import config

NO_LOGIN = "PREPPATH_NO_LOGIN"
CHAT, TOPICS = "Doubt chat", "Topics"


def main() -> None:
    st.set_page_config(page_title="PrepPath")
    load_settings()
    if os.environ.get(NO_LOGIN, "").strip() == "1":
        st.caption("Login is off (laptop mode, PREPPATH_NO_LOGIN=1).")
        if choose_page() == TOPICS:
            from preppath.lessons.publish import PublishedLessons  # what was last published
            from preppath.topics.publish import PublishedCopy

            topics_page.main(PublishedCopy(config.TOPICS_DIR), PublishedLessons(config.LESSONS_DIR))
        else:
            chat_page.main()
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

    from preppath.store import SupabaseStore

    store = SupabaseStore(accounts.client)
    if st.session_state.pop("new_login", False):
        try:
            store.save_student(user.username)
        except Exception:  # the chat still works; the error is logged
            store.log_error("save_student", "could not save the student row")
    page = choose_page()
    with st.sidebar:
        st.write(f"Logged in as **{user.username}**")
        if st.button("Log out"):
            login_page.end_session(accounts)
            st.rerun()
        with st.expander("Privacy"):
            login_page.privacy_notice(chat_page.llm_on())
    if page == TOPICS:
        topics_page.main(store, store)
    else:
        chat_page.main(store)


def choose_page() -> str:
    return st.sidebar.radio("Page", (CHAT, TOPICS), key="page")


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
