"""Listing every file under a course's Drive folders."""

from collections import deque
from collections.abc import Sequence

from preppath import config
from preppath.ingest.drive_client import (
    REQUEST_ERRORS,
    add_resource_key,
    describe_error,
    problem_reason,
)
from preppath.ingest.models import CrawlResult, FolderRef, Problem, RemoteFile

GOOGLE_TYPE_PREFIX = "application/vnd.google-apps."
FOLDER_TYPE = GOOGLE_TYPE_PREFIX + "folder"
SHORTCUT_TYPE = GOOGLE_TYPE_PREFIX + "shortcut"

# Drive returns only the fields that are asked for.
ITEM_FIELDS = (
    "id,name,mimeType,modifiedTime,size,md5Checksum,resourceKey,trashed,"
    "capabilities(canDownload,canListChildren),"
    "shortcutDetails(targetId,targetMimeType,targetResourceKey)"
)
LIST_FIELDS = f"nextPageToken,incompleteSearch,files({ITEM_FIELDS})"


def crawl(service, folders: Sequence[FolderRef]) -> CrawlResult:
    """Walk the folders and everything below them. Nothing is downloaded."""
    return _Crawler(service).run(folders)


class _Crawler:
    def __init__(self, service):
        self.service = service
        self.result = CrawlResult()
        self.seen: set[str] = set()  # IDs already handled, so nothing is done twice
        self.folders = deque()  # (folder ID, resource key, path) still to be listed
        self.shortcuts = deque()  # (shortcut, parent path) still to be followed

    def run(self, roots: Sequence[FolderRef]) -> CrawlResult:
        for root in roots:
            self._add_root(root)
        # A queue instead of recursion. Shortcuts wait until the real folders are
        # listed, so a file reachable both ways gets the path of its real location.
        while self.folders or self.shortcuts:
            if self.folders:
                self._list_folder(*self.folders.popleft())
            else:
                self._follow_shortcut(*self.shortcuts.popleft())
        return self.result

    def _add_root(self, root: FolderRef) -> None:
        # Asking about the root itself matters: listing a folder we cannot open
        # may just look empty.
        try:
            item = self._get(root.folder_id, root.resource_key)
        except REQUEST_ERRORS as error:
            self._report_unlisted(
                root.folder_id,
                root.folder_id,  # the folder's name is unknown
                problem_reason(error),
                describe_error(error),
            )
            return
        if item.get("trashed"):
            self._report_unlisted(root.folder_id, _join("", item["name"]), "trashed")
        elif item["mimeType"] != FOLDER_TYPE:
            path = _join("", item["name"])
            self._report_unlisted(root.folder_id, path, "not_a_folder")
        else:
            item.setdefault("resourceKey", root.resource_key)
            self._visit(item, parent_path="")

    def _list_folder(self, folder_id: str, resource_key: str | None, path: str) -> None:
        items, incomplete, page_token = [], False, None
        try:
            while True:
                request = self.service.files().list(
                    q=f"'{folder_id}' in parents and trashed = false",
                    fields=LIST_FIELDS,
                    pageSize=config.DRIVE_PAGE_SIZE,
                    pageToken=page_token,  # None on the first page
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                page = self._execute(request, folder_id, resource_key)
                items += page.get("files", [])
                incomplete = incomplete or page.get("incompleteSearch", False)
                page_token = page.get("nextPageToken")
                if not page_token:
                    break
        except REQUEST_ERRORS as error:  # items from earlier pages are still used
            self._report_unlisted(
                folder_id, path, problem_reason(error), describe_error(error)
            )
        if incomplete:
            self._report_unlisted(
                folder_id, path, "incomplete_listing", "Drive did not search everything"
            )
        # Sorted so that every run walks the tree in the same order.
        for item in sorted(items, key=lambda i: (i["name"], i["id"])):
            self._visit(item, path)

    def _visit(self, item: dict, parent_path: str) -> None:
        """Decide what to do with one folder, shortcut or file."""
        if item["id"] in self.seen:
            return
        self.seen.add(item["id"])
        path = _join(parent_path, item["name"])
        mime_type = item["mimeType"]
        capabilities = item.get("capabilities", {})
        if mime_type == SHORTCUT_TYPE:
            self.shortcuts.append((item, parent_path))
        elif mime_type == FOLDER_TYPE:
            if capabilities.get("canListChildren", True):
                self.folders.append((item["id"], item.get("resourceKey"), path))
            else:
                self._report_unlisted(
                    item["id"], path, "no_access", "the folder cannot be listed"
                )
        elif (
            mime_type.startswith(GOOGLE_TYPE_PREFIX)
            and mime_type not in config.DRIVE_EXPORTS
        ):
            self._report(item["id"], path, "unsupported_google_type", mime_type)
        elif not capabilities.get("canDownload", True):
            self._report(item["id"], path, "download_restricted")
        else:
            self.result.files.append(_remote_file(item, path))

    def _follow_shortcut(self, shortcut: dict, parent_path: str) -> None:
        shortcut_path = _join(parent_path, shortcut["name"])
        details = shortcut.get("shortcutDetails", {})
        target_id = details.get("targetId")
        if not target_id:
            self._report(shortcut["id"], shortcut_path, "broken_shortcut", "no target")
            return
        if target_id in self.seen:
            return  # already handled; this also stops shortcuts going in circles
        resource_key = details.get("targetResourceKey")
        try:
            target = self._get(target_id, resource_key)
        except REQUEST_ERRORS as error:
            reason = problem_reason(error)
            if reason == "not_found":
                reason = "broken_shortcut"
            # Drive may answer "not found" for something we merely cannot open, so
            # the target's ID is reported: an earlier copy is not marked removed.
            self._report(target_id, shortcut_path, reason, describe_error(error))
            if details.get("targetMimeType", FOLDER_TYPE) == FOLDER_TYPE:
                self.result.complete = False  # a folder's contents are unknown
            return
        if target.get("trashed"):  # certainly gone, so the shortcut's ID is used
            self._report(
                shortcut["id"],
                shortcut_path,
                "broken_shortcut",
                "the target is in the trash",
            )
            return
        target.setdefault("resourceKey", resource_key)
        self._visit(target, parent_path)  # recorded under the target's own name

    def _get(self, file_id: str, resource_key: str | None) -> dict:
        request = self.service.files().get(
            fileId=file_id, fields=ITEM_FIELDS, supportsAllDrives=True
        )
        return self._execute(request, file_id, resource_key)

    def _execute(self, request, file_id: str, resource_key: str | None) -> dict:
        add_resource_key(request, file_id, resource_key)
        # The library waits and retries on rate limits (403, 429) and server errors.
        return request.execute(num_retries=config.DRIVE_RETRIES)

    def _report(self, drive_id: str, path: str, reason: str, detail: str = "") -> None:
        self.result.problems.append(Problem(drive_id, path, reason, detail))

    def _report_unlisted(
        self, folder_id: str, path: str, reason: str, detail: str = ""
    ) -> None:
        """A folder was not fully listed, so missing files prove nothing."""
        self._report(folder_id, path, reason, detail)
        self.result.complete = False


def _join(parent_path: str, name: str) -> str:
    # A "/" inside a Drive name would otherwise look like an extra folder level.
    name = name.replace("/", "_")
    return f"{parent_path}/{name}" if parent_path else name


def _remote_file(item: dict, path: str) -> RemoteFile:
    size = item.get("size")  # Drive sends the size as text
    return RemoteFile(
        drive_id=item["id"],
        name=item["name"],
        path=path,
        mime_type=item["mimeType"],
        modified_time=item.get("modifiedTime", ""),
        size=None if size is None else int(size),
        md5=item.get("md5Checksum"),
        resource_key=item.get("resourceKey"),
    )
