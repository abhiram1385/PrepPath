"""Signing in to Google Drive, and small helpers for Drive requests."""

import json
from http.client import HTTPException
from pathlib import Path

import httplib2
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from preppath import config

# Items shared by an older kind of link also need their "resource key" sent along.
RESOURCE_KEY_HEADER = "X-Goog-Drive-Resource-Keys"

# What a request can raise when Drive says no or the network fails. A failed
# sign-in (RefreshError) is left out on purpose: it would affect every request.
REQUEST_ERRORS = (
    HttpError,
    httplib2.HttpLib2Error,
    HTTPException,
    OSError,
    TransportError,
)

# Error codes Drive uses when a limit on how much we may ask for is reached
RATE_LIMIT_CODES = {
    "rateLimitExceeded",
    "userRateLimitExceeded",
    "dailyLimitExceeded",
    "downloadQuotaExceeded",
}


def build_service(client_file: Path, token_file: Path = config.DRIVE_TOKEN_FILE):
    """Return a read-only Drive v3 service, signing in through the browser if needed."""
    credentials = _load_credentials(Path(client_file), Path(token_file))
    # The description of the Drive API ships with the library, so this is offline.
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def _load_credentials(client_file: Path, token_file: Path) -> Credentials:
    """Use the saved token if possible, then a refresh, then a new sign-in."""
    credentials = _read_token(token_file)
    if credentials and credentials.valid:
        return credentials
    if not (credentials and _refresh(credentials)):
        credentials = _sign_in(client_file)
    # The token gives access to Drive: it is saved here and never printed.
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(credentials.to_json(), encoding="utf-8")
    return credentials


def _read_token(token_file: Path) -> Credentials | None:
    if not token_file.is_file():
        return None
    try:
        return Credentials.from_authorized_user_file(
            str(token_file), list(config.DRIVE_SCOPES)
        )
    except ValueError:  # damaged file: signing in again replaces it
        return None


def _refresh(credentials: Credentials) -> bool:
    """Get a new access token without opening the browser, if Google allows it."""
    if not credentials.refresh_token:
        return False
    try:
        credentials.refresh(Request())
    except RefreshError:  # apps in test mode lose access after 7 days
        return False
    return True


def _sign_in(client_file: Path) -> Credentials:
    if not client_file.is_file():
        raise FileNotFoundError(
            f"Google OAuth client file not found: {client_file}. Create a Desktop "
            "app client and save its JSON file there (see docs/setup.md, "
            "Google Drive access)."
        )
    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_file), list(config.DRIVE_SCOPES)
    )
    return flow.run_local_server(port=0)  # port 0 means any free port


def add_resource_key(request, file_id: str, resource_key: str | None) -> None:
    """Attach an item's resource key to a request, if the item has one."""
    if resource_key:
        request.headers[RESOURCE_KEY_HEADER] = f"{file_id}/{resource_key}"


def _error_codes(error: HttpError) -> set[str]:
    """The short codes, such as "notFound", inside Drive's error reply."""
    try:
        return {item["reason"] for item in json.loads(error.content)["error"]["errors"]}
    except (ValueError, KeyError, TypeError):
        return set()


def problem_reason(error: Exception) -> str:
    """Turn a failed request into the short code stored in Problem.reason."""
    if not isinstance(error, HttpError):
        return "request_failed"
    codes = _error_codes(error)
    if "exportSizeLimitExceeded" in codes:
        return "export_too_large"
    # Checked before 403, because Drive also uses 403 for rate limits.
    if error.resp.status == 429 or codes & RATE_LIMIT_CODES:
        return "rate_limited"
    if error.resp.status == 404:
        return "not_found"
    if error.resp.status == 403:
        return "no_access"
    return "request_failed"


def describe_error(error: Exception) -> str:
    """Text for Problem.detail. Request URLs are left out, as they may hold keys."""
    if isinstance(error, HttpError):
        codes = ", ".join(sorted(_error_codes(error)))
        return f"HTTP {error.resp.status} {codes}: {error.reason}"
    if isinstance(error, OSError) and error.strerror:
        return f"{type(error).__name__}: {error.strerror}"
    return type(error).__name__
