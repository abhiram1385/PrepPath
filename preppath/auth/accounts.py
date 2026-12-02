"""Login with the IITK username and a separate PrepPath password (our own code).

How it works, for sign-up and for a forgotten password alike:

1. The student types their IITK username; we add @iitk.ac.in ourselves.
2. Supabase emails a one-time code to that address. Typing the code back proves
   the student can read that mailbox.
3. The student sets a PrepPath password. Later logins use username + password.

The app never asks for, sees or stores the IITK password. Supabase stores the
PrepPath password (hashed); this code only passes it on. Only @iitk.ac.in
addresses can make an account: this file checks it, and so does a hook inside
Supabase (supabase/migrations), which the app cannot bypass.

`Accounts` is the small interface the screens use; `SupabaseAccounts` is the
real one. Each browser session gets its own instance, because the Supabase
client keeps the signed-in user's tokens in memory.
"""

import re
from dataclasses import dataclass
from typing import Protocol

from preppath import config


class AuthError(Exception):
    """A login step failed. The message is safe to show to the student."""


@dataclass(frozen=True)
class User:
    id: str
    email: str

    @property
    def username(self) -> str:
        return self.email.split("@", 1)[0]


class Accounts(Protocol):
    def send_code(self, email: str) -> None: ...

    def verify_code(self, email: str, code: str) -> User: ...

    def set_password(self, password: str) -> None: ...

    def sign_in(self, email: str, password: str) -> User: ...

    def sign_out(self) -> None: ...

    def current_user(self) -> User | None: ...


# ----------------------------------------------------------------- checks

DOMAIN_SUFFIX = "@" + config.ALLOWED_EMAIL_DOMAIN


def username_from(text: str) -> str:
    """The IITK username from what the student typed ("AbcD24" or a pasted
    "abcd24@iitk.ac.in" both give "abcd24")."""
    username = (text or "").strip().lower()
    if username.endswith(DOMAIN_SUFFIX):
        username = username[: -len(DOMAIN_SUFFIX)]
    if "@" in username:
        raise AuthError(f"Use your IITK username: the part before {DOMAIN_SUFFIX}. "
                        "Other email addresses cannot make an account.")
    if not re.fullmatch(config.USERNAME_PATTERN, username):
        raise AuthError(f"Enter your IITK username, the part before {DOMAIN_SUFFIX}.")
    return username


def email_for(username: str) -> str:
    return username_from(username) + DOMAIN_SUFFIX


def check_code(code: str) -> str:
    code = (code or "").strip().replace(" ", "")
    low, high = config.LOGIN_CODE_DIGITS
    if not (code.isascii() and code.isdigit() and low <= len(code) <= high):
        raise AuthError("Enter the number from the email, digits only.")
    return code


def check_password(password: str, username: str) -> None:
    """Our checks; Supabase applies its own settings as well."""
    if len(password or "") < config.MIN_PASSWORD_LENGTH:
        raise AuthError(f"Use at least {config.MIN_PASSWORD_LENGTH} characters.")
    if username and username in password.lower():
        raise AuthError("Do not put your username in your password.")


# ----------------------------------------------------------------- Supabase

# Supabase error codes (supabase_auth.errors.ErrorCode) and what the student sees.
MESSAGES = {
    "invalid_credentials": "Wrong username or password.",
    "otp_expired": "That code is wrong or has expired. Ask for a new one.",
    "email_not_confirmed": "This account was never confirmed. Use 'Get a code' to finish it.",
    "same_password": "That is already your password. Choose a new one.",
    "weak_password": "That password is too weak. Make it longer, with letters and numbers.",
    "over_email_send_rate_limit": "Too many emails were sent just now. Wait a few minutes and try again.",
    "over_request_rate_limit": "Too many attempts just now. Wait a few minutes and try again.",
    "email_address_not_authorized": "Login emails cannot be sent to this address yet. "
                                    "The app's email service is not set up; tell the project owner.",
    "email_address_invalid": "That email address was not accepted.",
    "signup_disabled": "New accounts are switched off for now.",
    "session_not_found": "You were signed out. Log in again.",
}
DOMAIN_REFUSED = f"Only {DOMAIN_SUFFIX} accounts can sign up."
UNAVAILABLE = "The login service could not be reached. Try again in a minute."
FAILED = "Login failed. Try again in a minute."


class SupabaseAccounts:
    """One Supabase client per browser session; tokens stay in its memory."""

    def __init__(self, client):
        self._client = client

    @classmethod
    def connect(cls, url: str, publishable_key: str) -> "SupabaseAccounts":
        from supabase import create_client
        from supabase.lib.client_options import SyncClientOptions

        # No background refresh thread per student: current_user() refreshes
        # the token when it is about to expire.
        options = SyncClientOptions(auto_refresh_token=False, persist_session=True)
        return cls(create_client(url, publishable_key, options=options))

    @property
    def client(self):
        """For database calls as this student (row-level security applies)."""
        return self._client

    def send_code(self, email: str) -> None:
        self._call(self._client.auth.sign_in_with_otp,
                   {"email": email, "options": {"should_create_user": True}})

    def verify_code(self, email: str, code: str) -> User:
        response = self._call(self._client.auth.verify_otp,
                              {"email": email, "token": code, "type": "email"})
        return _user(response)

    def set_password(self, password: str) -> None:
        self._call(self._client.auth.update_user, {"password": password})

    def sign_in(self, email: str, password: str) -> User:
        response = self._call(self._client.auth.sign_in_with_password,
                              {"email": email, "password": password})
        return _user(response)

    def sign_out(self) -> None:
        try:
            self._client.auth.sign_out()
        except Exception:  # signing out locally must work even if Supabase is down
            pass

    def current_user(self) -> User | None:
        """The signed-in student, refreshing an expiring token; None if signed out."""
        try:
            session = self._client.auth.get_session()
        except Exception:
            return None
        if session is None or session.user is None:
            return None
        return User(session.user.id, session.user.email or "")

    def _call(self, method, *args):
        from supabase_auth.errors import AuthApiError, AuthError as SupabaseAuthError

        try:
            return method(*args)
        except AuthApiError as error:
            raise AuthError(_message(error.code, error.status, str(error))) from None
        except SupabaseAuthError as error:
            raise AuthError(_message(getattr(error, "code", None), None, str(error))) from None
        except OSError:
            raise AuthError(UNAVAILABLE) from None
        except Exception as error:  # httpx errors are not OSError subclasses
            if type(error).__module__.startswith("httpx"):
                raise AuthError(UNAVAILABLE) from None
            raise


def _message(code, status, text: str) -> str:
    if code in MESSAGES:
        return MESSAGES[code]
    if DOMAIN_SUFFIX in text or (code or "").startswith("hook_"):
        return DOMAIN_REFUSED
    if status == 429:
        return MESSAGES["over_request_rate_limit"]
    return FAILED


def _user(response) -> User:
    user = getattr(response, "user", None)
    if user is None:
        raise AuthError(FAILED)
    return User(user.id, user.email or "")
