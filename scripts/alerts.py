"""Send one test alert email from the laptop (Phase 11).

    python -m scripts.alerts test

Needs in .env: ALERT_SMTP_USER (the Gmail account), ALERT_SMTP_PASSWORD (its app
password) and ALERT_TO (the address that gets the alerts). It sends one email
through Gmail and says whether it went; it never prints the password or the
address, and writes nothing to the database. It always sends for real, even
with PREPPATH_NO_LOGIN=1 in .env.
"""

import argparse
import smtplib
import sys

from preppath import alerts, config

HINTS = {
    smtplib.SMTPAuthenticationError: "Gmail refused the user or the app password. Check ALERT_SMTP_USER "
                                     "and ALERT_SMTP_PASSWORD (a 16-letter app password, made with 2-Step "
                                     "Verification on).",
    smtplib.SMTPRecipientsRefused: "Gmail refused the ALERT_TO address.",
}


def main(argv: list[str] | None = None, mailer_class=alerts.SmtpMailer) -> int:
    parser = argparse.ArgumentParser(description="PrepPath: send a test alert email")
    parser.add_argument("command", choices=("test",))
    parser.parse_args(argv)
    config.load_env()
    try:
        settings = config.require_settings("alerts")
    except config.MissingSettingsError as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    alert = alerts.Alert(0, config.ALERT_TEST_KIND, 0, config.ALERT_WINDOW_MINUTES)
    mailer = mailer_class(settings["ALERT_SMTP_USER"], settings["ALERT_SMTP_PASSWORD"])
    try:
        mailer.send(settings["ALERT_TO"], alerts.subject(alert), alerts.body(alert))
    except Exception as error:  # only the type and our hint: no server message, no secret
        hint = next((text for kind, text in HINTS.items() if isinstance(error, kind)),
                    "Check the internet connection and the three settings.")
        print(f"Not sent ({type(error).__name__}). {hint}", file=sys.stderr)
        return 1
    print("Sent a test alert to the ALERT_TO address. Check its inbox, and spam.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
