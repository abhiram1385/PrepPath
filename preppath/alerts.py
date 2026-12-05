"""Error alerts by email (Phase 11, owner's request 2026-12-06).

When the app logs an error (SupabaseStore.log_error), it asks the database in the
same request whether an alert is due (error_alert() in
supabase/migrations/0011_alerts.sql, which counts, decides and records in one
locked call) and, if so, emails the owner through Gmail's SMTP server. Community
Cloud has no background worker, so the alert rides on the request that met the
error.

The email holds only the kind of error, the count, the window and the time:
never a question, a student's email or a user id. Nothing here may break a
student's page: every step is caught, failures go to the server log only, and
this module never logs an error itself, so a failed alert cannot set off
another one. On the laptop (PREPPATH_NO_LOGIN=1) the alert is printed, not sent.
"""

import os
import smtplib
import ssl
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from preppath import config

OFF, NOT_DUE, SENT, FAILED = "off", "not due", "sent", "failed"


@dataclass(frozen=True)
class Alert:
    id: int
    kind: str
    count: int
    window_minutes: int


def alert_from(rows, kind: str) -> Alert | None:
    """The row error_alert() or admin_test_alert() returned, or None (not due)."""
    if not rows:
        return None
    row = rows[0]
    return Alert(int(row["alert_id"]), kind, int(row["error_count"]), int(row["window_minutes"]))


def subject(alert: Alert) -> str:
    if alert.kind == config.ALERT_TEST_KIND:
        return "PrepPath alert: test"
    return f'PrepPath alert: "{alert.kind}" errors'


def body(alert: Alert, now: datetime | None = None) -> str:
    when = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(config.DAY_TIMEZONE))
    stamp = when.strftime("%d-%m-%Y, %H:%M") + " IST"
    if alert.kind == config.ALERT_TEST_KIND:
        first = f"A test alert from PrepPath ({stamp}). Alerts reach this address."
    else:
        first = (f'{alert.count} "{alert.kind}" errors in the last {alert.window_minutes} minutes '
                 f"({stamp}).")
    return (f"{first}\n\n"
            "Details are on the Admin page, under Monitoring. "
            f"No more than one alert per kind every {config.ALERT_COOLDOWN_MINUTES} minutes "
            f"and {config.ALERT_MAX_PER_DAY} a day.\n")


class SmtpMailer:
    """Gmail over SSL with the account's app password."""

    def __init__(self, user: str, password: str, host: str = config.ALERT_SMTP_HOST,
                 port: int = config.ALERT_SMTP_PORT, timeout: float = config.ALERT_SMTP_TIMEOUT_SECONDS):
        self.user, self._password, self.host, self.port, self.timeout = user, password, host, port, timeout

    def send(self, to: str, subject_line: str, text: str) -> None:
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self.user, to, subject_line
        message.set_content(text)
        with smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout,
                              context=ssl.create_default_context()) as server:
            server.login(self.user, self._password)
            server.send_message(message)


class PrintMailer:
    """Laptop mode: shows the alert in the terminal instead of sending it."""

    def send(self, to: str, subject_line: str, text: str) -> None:
        print(f"[alert, not sent: laptop mode] {subject_line}\n{text}")


def laptop_mode(env: Mapping[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return env.get(config.NO_LOGIN_SETTING, "").strip() == "1"


def mailer_and_recipient(env: Mapping[str, str] | None = None):
    """(mailer, address). Raises config.MissingSettingsError without the settings."""
    if laptop_mode(env):
        return PrintMailer(), "(laptop)"
    settings = config.require_settings("alerts", env)
    return SmtpMailer(settings["ALERT_SMTP_USER"], settings["ALERT_SMTP_PASSWORD"]), settings["ALERT_TO"]


def after_error(kind: str, decide: Callable[[str], Alert | None],
                record: Callable[[int, bool], None], *, make=None,
                env: Mapping[str, str] | None = None, now: datetime | None = None) -> str:
    """Called after an error was logged. decide(kind) asks the database (Alert or
    None); record(id, sent) stores the outcome. Returns what happened; never raises."""
    if not config.ALERTS_ENABLED:
        return OFF
    try:
        alert = decide(kind)
    except Exception as error:
        _note("could not ask whether an alert is due", error)
        return FAILED
    if alert is None:
        return NOT_DUE
    return deliver(alert, record, make=make, env=env, now=now)


def deliver(alert: Alert, record: Callable[[int, bool], None], *, make=None,
            env: Mapping[str, str] | None = None, now: datetime | None = None) -> str:
    """Emails a recorded alert and marks it sent or failed. Never raises. make(env)
    gives (mailer, address); by default the settings decide (mailer_and_recipient)."""
    try:
        mailer, to = (make or mailer_and_recipient)(env)
        mailer.send(to, subject(alert), body(alert, now))
        sent = True
    except Exception as error:
        _note("could not send the alert email", error)
        sent = False
    try:
        record(alert.id, sent)
    except Exception as error:
        _note("could not mark the alert", error)
    return SENT if sent else FAILED


def _note(what: str, error: Exception) -> None:
    """The server log only, and only the error's type: an SMTP or database message
    is not shown, and nothing is written to the error log (no alert loop)."""
    try:
        print(f"PrepPath alert: {what} ({type(error).__name__})", file=sys.stderr)
    except Exception:
        pass
