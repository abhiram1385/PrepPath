import contextlib
import io
import json
import logging
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import httplib2
from google.auth.exceptions import RefreshError, TransportError
from google.oauth2.credentials import Credentials
from googleapiclient.errors import HttpError

from preppath import config
from preppath.ingest import drive_client

# Invented values: none of these belong to a real account.
OLD_TOKEN = "invented-old-access-token"
NEW_TOKEN = "invented-new-access-token"
REFRESH_TOKEN = "invented-refresh-token"


def credentials(token=OLD_TOKEN, hours=1, refresh_token=REFRESH_TOKEN):
    now = datetime.now(timezone.utc).replace(tzinfo=None)  # the library uses naive UTC
    return Credentials(
        token=token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id="invented-client-id",
        client_secret="invented-client-secret",
        scopes=list(config.DRIVE_SCOPES),
        expiry=now + timedelta(hours=hours),
    )


def renew(self, request):
    """Stands in for a successful refresh."""
    self.token = NEW_TOKEN
    self.expiry = credentials().expiry


class BuildServiceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client_file = Path(folder.name) / "client.json"
        self.client_file.write_text("{}", encoding="utf-8")
        self.token_file = Path(folder.name) / "secrets" / "token.json"
        # Nothing in these tests may reach Google or open a browser.
        self.flow = self.patch(drive_client.InstalledAppFlow, "from_client_secrets_file")
        self.sign_in = self.flow.return_value.run_local_server
        self.sign_in.return_value = credentials(NEW_TOKEN)
        self.refresh = self.patch(
            Credentials, "refresh", autospec=True, side_effect=renew
        )

    def patch(self, target, name, **options):
        patcher = mock.patch.object(target, name, **options)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def save(self, saved):
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        self.token_file.write_text(saved.to_json(), encoding="utf-8")

    def saved_token(self):
        return json.loads(self.token_file.read_text(encoding="utf-8"))["token"]

    def build(self):
        return drive_client.build_service(self.client_file, self.token_file)

    def used_token(self, service):
        return service._http.credentials.token

    def test_first_run_signs_in_read_only_and_saves_the_token(self):
        service = self.build()
        self.assertEqual(self.used_token(service), NEW_TOKEN)
        self.assertEqual(self.saved_token(), NEW_TOKEN)
        self.flow.assert_called_once_with(
            str(self.client_file),
            ["https://www.googleapis.com/auth/drive.readonly"],
        )
        self.sign_in.assert_called_once_with(port=0)
        self.assertTrue(hasattr(service, "files"))

    def test_valid_saved_token_is_reused_without_the_client_file(self):
        self.save(credentials())
        self.client_file.unlink()
        self.assertEqual(self.used_token(self.build()), OLD_TOKEN)
        self.refresh.assert_not_called()
        self.sign_in.assert_not_called()

    def test_expired_token_is_refreshed_and_saved(self):
        self.save(credentials(hours=-1))
        self.assertEqual(self.used_token(self.build()), NEW_TOKEN)
        self.assertEqual(self.saved_token(), NEW_TOKEN)
        self.refresh.assert_called_once()
        self.sign_in.assert_not_called()

    def test_failed_refresh_signs_in_again(self):
        self.save(credentials(hours=-1))
        self.refresh.side_effect = RefreshError("invalid_grant")
        self.assertEqual(self.used_token(self.build()), NEW_TOKEN)
        self.sign_in.assert_called_once()
        self.assertEqual(self.saved_token(), NEW_TOKEN)

    def test_expired_token_without_refresh_token_signs_in(self):
        self.save(credentials(hours=-1, refresh_token=None))
        self.build()
        self.refresh.assert_not_called()
        self.sign_in.assert_called_once()

    def test_damaged_token_file_signs_in(self):
        self.token_file.parent.mkdir(parents=True)
        for damaged in ("not json", "{}"):
            self.token_file.write_text(damaged, encoding="utf-8")
            self.build()
            self.assertEqual(self.saved_token(), NEW_TOKEN)
        self.assertEqual(self.sign_in.call_count, 2)

    def test_network_failure_during_refresh_does_not_start_a_sign_in(self):
        self.save(credentials(hours=-1))
        self.refresh.side_effect = TransportError("offline")
        with self.assertRaises(TransportError):
            self.build()
        self.sign_in.assert_not_called()
        self.assertEqual(self.saved_token(), OLD_TOKEN)

    def test_missing_client_file_points_to_the_setup_guide(self):
        self.client_file.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "docs/setup.md"):
            self.build()
        self.sign_in.assert_not_called()

    def test_tokens_are_never_printed_or_logged(self):
        self.save(credentials(hours=-1))
        output = io.StringIO()
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger(__name__).debug("assertLogs needs one record")
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                self.build()
        everything = output.getvalue() + "\n".join(logs.output)
        for secret in (OLD_TOKEN, NEW_TOKEN, REFRESH_TOKEN):
            self.assertNotIn(secret, everything)


def http_error(status, codes, uri="https://example.invalid/file?key=hidden"):
    body = {"error": {"message": "invented", "errors": [{"reason": c} for c in codes]}}
    response = httplib2.Response({"status": str(status)})
    return HttpError(response, json.dumps(body).encode(), uri=uri)


class HelperTest(unittest.TestCase):
    def test_resource_key_header(self):
        request = mock.Mock(headers={})
        drive_client.add_resource_key(request, "id1", None)
        self.assertEqual(request.headers, {})
        drive_client.add_resource_key(request, "id1", "key1")
        self.assertEqual(
            request.headers, {"X-Goog-Drive-Resource-Keys": "id1/key1"}
        )

    def test_problem_reasons(self):
        cases = [
            (404, ["notFound"], "not_found"),
            (403, ["insufficientFilePermissions"], "no_access"),
            (403, ["userRateLimitExceeded"], "rate_limited"),
            (429, [], "rate_limited"),
            (403, ["exportSizeLimitExceeded"], "export_too_large"),
            (500, ["backendError"], "request_failed"),
        ]
        for status, codes, expected in cases:
            with self.subTest(status=status, codes=codes):
                error = http_error(status, codes)
                self.assertEqual(drive_client.problem_reason(error), expected)
        self.assertEqual(
            drive_client.problem_reason(ConnectionError()), "request_failed"
        )

    def test_reply_that_is_not_json_is_still_classified(self):
        error = HttpError(httplib2.Response({"status": "403"}), b"<html>")
        self.assertEqual(drive_client.problem_reason(error), "no_access")

    def test_description_has_the_code_but_no_url(self):
        text = drive_client.describe_error(http_error(404, ["notFound"]))
        self.assertEqual(text, "HTTP 404 notFound: invented")
        unknown = RuntimeError("https://example.invalid/?key=hidden")
        self.assertEqual(drive_client.describe_error(unknown), "RuntimeError")


if __name__ == "__main__":
    unittest.main()
