"""A pretend Google Drive for tests.

It replaces only the network layer under Google's real client library, so the
tests still run the library's request building, retries and chunked downloads.
All IDs, names and contents are invented.
"""

import hashlib
import json
import re
from urllib.parse import parse_qs, urlsplit

import httplib2
from googleapiclient.discovery import build

PDF = "application/pdf"
FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"
GOOGLE_DOC = "application/vnd.google-apps.document"
GOOGLE_SLIDES = "application/vnd.google-apps.presentation"
GOOGLE_SHEET = "application/vnd.google-apps.spreadsheet"

LIST_QUERY = re.compile(r"'([^']+)' in parents and trashed = false")


class FakeDrive:
    def __init__(self, page_size: int = 2):
        self.page_size = page_size  # small, so tests go through several pages
        self.items = {}  # ID -> metadata as Drive would return it
        self.children = {}  # folder ID -> IDs inside it
        self.contents = {}  # ID -> bytes served by a download or an export
        self.incomplete = set()  # folder IDs whose listing says incompleteSearch
        self.failures = {}  # (action, ID) -> what to do instead of answering
        self.requests = []  # (action, ID, query parameters, headers)

    def service(self):
        return build(
            "drive", "v3", http=self, static_discovery=True, cache_discovery=False
        )

    # Building the pretend folder tree

    def add(self, item_id, name, mime_type, parent=None, **fields) -> dict:
        self.items[item_id] = {
            "id": item_id,
            "name": name,
            "mimeType": mime_type,
            "modifiedTime": "2025-01-01T00:00:00.000Z",
            "trashed": False,
            "capabilities": {"canDownload": True, "canListChildren": True},
            **fields,
        }
        if parent:
            self.link(parent, item_id)
        return self.items[item_id]

    def link(self, parent, item_id) -> None:
        self.children.setdefault(parent, []).append(item_id)

    def folder(self, item_id, name, parent=None, **fields) -> dict:
        return self.add(item_id, name, FOLDER, parent, **fields)

    def file(
        self, item_id, name, parent=None, content=b"invented", mime_type=PDF, **fields
    ) -> dict:
        self.contents[item_id] = content
        fields.setdefault("size", str(len(content)))
        fields.setdefault("md5Checksum", hashlib.md5(content).hexdigest())
        return self.add(item_id, name, mime_type, parent, **fields)

    def google_file(
        self, item_id, name, parent=None, mime_type=GOOGLE_DOC, exported=b"exported"
    ) -> dict:
        self.contents[item_id] = exported
        return self.add(item_id, name, mime_type, parent)

    def shortcut(
        self, item_id, name, parent, target_id, target_type=PDF, target_key=None
    ) -> dict:
        details = {"targetId": target_id, "targetMimeType": target_type}
        if target_key:
            details["targetResourceKey"] = target_key
        return self.add(item_id, name, SHORTCUT, parent, shortcutDetails=details)

    def fail(
        self,
        action,
        item_id,
        status=404,
        reason="notFound",
        times=None,
        after=0,
        error=None,
    ) -> None:
        """Make requests fail. action is "get", "list", "media" or "export".

        The first `after` requests succeed, then `times` requests fail (None means
        all of them). If `error` is given it is raised instead of an HTTP reply.
        """
        self.failures[action, item_id] = {
            "status": status,
            "reason": reason,
            "times": times,
            "after": after,
            "error": error,
        }

    def actions(self, action) -> list[str]:
        """IDs of the requests of one kind, in order."""
        return [item_id for kind, item_id, _, _ in self.requests if kind == action]

    # The part the client library calls (same shape as httplib2.Http.request)

    def request(self, uri, method="GET", body=None, headers=None, **kwargs):
        url = urlsplit(uri)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        headers = dict(headers or {})
        parts = url.path.split("/files", 1)[1].strip("/").split("/")
        if parts == [""]:
            action, item_id = "list", LIST_QUERY.fullmatch(query["q"]).group(1)
        elif parts[-1] == "export":
            action, item_id = "export", parts[0]
        else:
            action = "media" if query.get("alt") == "media" else "get"
            item_id = parts[0]
        self.requests.append((action, item_id, query, headers))

        failure = self.failures.get((action, item_id))
        if failure:
            if failure["after"]:
                failure["after"] -= 1
            elif failure["times"] != 0:
                if failure["times"]:
                    failure["times"] -= 1
                if failure["error"]:
                    raise failure["error"]
                return _error(failure["status"], failure["reason"])

        if action == "list":
            return self._list(item_id, query)
        if item_id not in self.items:
            return _error(404, "notFound")
        if action == "get":
            return _reply(200, json.dumps(self.items[item_id]).encode())
        return self._send(self.contents[item_id], headers["range"])

    def _list(self, folder_id, query):
        visible = [
            self.items[child]
            for child in self.children.get(folder_id, [])
            if not self.items[child]["trashed"]
        ]
        start = int(query.get("pageToken", 0))
        end = start + self.page_size
        page = {
            "files": visible[start:end],
            "incompleteSearch": folder_id in self.incomplete,
        }
        if end < len(visible):
            page["nextPageToken"] = str(end)
        return _reply(200, json.dumps(page).encode())

    def _send(self, content, range_header):
        """Answer a request for the bytes "bytes=first-last"."""
        if not content:
            return _reply(416, b"", {"content-range": "bytes */0"})
        first, last = map(int, range_header.removeprefix("bytes=").split("-"))
        chunk = content[first : last + 1]
        span = f"bytes {first}-{first + len(chunk) - 1}/{len(content)}"
        return _reply(206, chunk, {"content-range": span})


def _reply(status, content=b"", headers=None):
    return httplib2.Response({"status": str(status), **(headers or {})}), content


def _error(status, reason):
    body = {
        "error": {
            "code": status,
            "message": f"invented {reason} message",
            "errors": [{"reason": reason}],
        }
    }
    return _reply(status, json.dumps(body).encode())
