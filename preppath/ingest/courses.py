"""Courses are data: they are read from a local JSON file, never written in code."""

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from preppath.config import COURSES_FILE
from preppath.ingest.models import Course, FolderRef

ID_PATTERN = re.compile(r"[A-Za-z0-9_-]+")
CODE_PATTERN = re.compile(r"[A-Za-z0-9_-]+")  # the code is used in file names


def parse_folder_url(url: str) -> FolderRef:
    """Read the folder ID, and resource key if present, from a Drive link."""
    parts = urlparse(url.strip())
    query = parse_qs(parts.query)
    segments = [s for s in parts.path.split("/") if s]
    folder_id = None
    if "folders" in segments[:-1]:
        folder_id = segments[segments.index("folders") + 1]
    elif "id" in query:
        folder_id = query["id"][0]
    if (
        parts.hostname != "drive.google.com"
        or not folder_id
        or not ID_PATTERN.fullmatch(folder_id)
    ):
        raise ValueError(f"Not a Google Drive folder link: {url!r}")
    resource_key = query.get("resourcekey", [None])[0]
    return FolderRef(folder_id, resource_key)


def load_courses(path: Path = COURSES_FILE) -> dict[str, Course]:
    """Return courses by code. The file format is shown in docs/setup.md."""
    data = json.loads(path.read_text(encoding="utf-8"))
    courses = {}
    for entry in data["courses"]:
        code = entry["code"]
        if not CODE_PATTERN.fullmatch(code):
            raise ValueError(f"Course code may only use letters and digits: {code!r}")
        if code in courses:
            raise ValueError(f"Course {code} is listed twice")
        folders = tuple(parse_folder_url(url) for url in entry["drive_folders"])
        if not folders:
            raise ValueError(f"Course {code} has no Drive folders")
        courses[code] = Course(code, entry["name"], folders)
    return courses
