"""The shared guest account (2026-12-06, owner's request).

Visitors log in as one account, "guest" (guest@iitk.ac.in), from the Guest tab, where
the username and password are already filled in: no sign-up and no code by email. The
owner creates the account in the Supabase dashboard and gives its password to the app
as the GUEST_PASSWORD secret; without it the Guest tab is not shown.

All guests are one account to the database, so their study data and daily question cap
are shared. Their saved Ask chats are kept apart by a random key that each browser keeps
(local storage and a cookie) and sends to the app: PrepPath lists, opens, changes and
deletes only the chats with this browser's key (0010_guest_chats.sql), so the same
visitor finds their chats again and other visitors do not see them.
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


# Our own fixed script, mounted as a Streamlit component (st.components.v2) while a guest
# logs in. It finds this browser's key (local storage, or the cookie an earlier version
# set), or else keeps the new key the app offers, saves it in both places, and sends it
# back to the app. The browser has to send it: on Streamlit Community Cloud the app does
# not receive the browser's cookies (found on the deployed app, 2026-12-06). Only
# constants are written into the script; the offered key comes in as data and is checked
# against the same pattern before it is used.
BROWSER_KEY_JS = """export default function (component) {
  const { data, setStateValue } = component;
  const NAME = "%(name)s";
  const ok = (value) => typeof value === "string" && /^%(pattern)s$/.test(value);
  let key = null;
  try { key = window.localStorage.getItem(NAME); } catch (error) {}
  if (!ok(key)) {
    const found = document.cookie.split("; ").find((c) => c.startsWith(NAME + "="));
    key = found ? found.slice(NAME.length + 1) : null;
  }
  if (!ok(key)) key = ok(data) ? data : null;
  if (!ok(key)) return;
  try { window.localStorage.setItem(NAME, key); } catch (error) {}
  const secure = location.protocol === "https:" ? "; Secure" : "";
  document.cookie = NAME + "=" + key + "; Max-Age=%(max_age)d; Path=/; SameSite=Lax" + secure;
  setStateValue("guest_key", key);
}
""" % {"name": config.GUEST_COOKIE, "pattern": config.GUEST_KEY_PATTERN,
       "max_age": config.GUEST_COOKIE_DAYS * 24 * 3600}
