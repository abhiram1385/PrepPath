"""The shared guest account (2026-12-06, owner's request).

Visitors log in as one account, "guest" (guest@iitk.ac.in), from the Guest tab, where
the username and password are already filled in: no sign-up and no code by email. The
owner creates the account in the Supabase dashboard and gives its password to the app
as the GUEST_PASSWORD secret; without it the Guest tab is not shown.

All guests are one account to the database, so their study data and daily question cap
are shared. Their saved Ask chats are kept apart by a random key that each browser keeps
in a cookie: PrepPath lists, opens, changes and deletes only the chats with this
browser's key (0010_guest_chats.sql), so the same visitor finds their chats again and
other visitors do not see them.
"""

import os
import re
import secrets
from collections.abc import Mapping

from preppath import config


def password(env: Mapping[str, str] | None = None) -> str:
    """The guest account's password from the settings, or "" (no Guest tab)."""
    env = os.environ if env is None else env
    return (env.get(config.GUEST_PASSWORD_SETTING) or "").strip()


def is_guest(username: str) -> bool:
    return username == config.GUEST_USERNAME


def valid_key(value) -> bool:
    return isinstance(value, str) and re.fullmatch(config.GUEST_KEY_PATTERN, value) is not None


def new_key() -> str:
    """A random key for a browser that has none (32 URL-safe characters)."""
    return secrets.token_urlsafe(24)


def cookie_script(key: str) -> str:
    """Our own fixed script that keeps the key in this browser's cookie for a year.
    Only a checked key (letters, digits, - and _) is ever placed inside it."""
    if not valid_key(key):
        raise ValueError("Not a guest key.")
    max_age = config.GUEST_COOKIE_DAYS * 24 * 3600
    return ("<script>\n(() => {\n"
            '  const secure = location.protocol === "https:" ? "; Secure" : "";\n'
            f'  document.cookie = "{config.GUEST_COOKIE}={key}; Max-Age={max_age}; Path=/; SameSite=Lax"'
            " + secure;\n})();\n</script>")
