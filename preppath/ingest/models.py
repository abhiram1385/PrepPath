"""Records shared by the ingestion modules."""

from dataclasses import dataclass, field

# Labels
DOC_TYPES = (
    "lecture_notes",
    "slides",
    "book",
    "pyq",  # a past question paper without solutions
    "assignment",
    "solution",  # solutions to an exam, quiz or assignment
    "tutorial",  # tutorial or practice problems
    "lab",
    "handout",  # course handout or syllabus
    "other",
    "unknown",
)
EXAM_TYPES = ("midsem", "endsem", "quiz", "none", "unknown")  # "none": not an exam

# Download status of a document
PENDING = "pending"
DOWNLOADED = "downloaded"
FAILED = "failed"
REMOVED = "removed"  # no longer found in Drive; the local copy is kept

# Privacy and quality flags. Any flagged file must never be sent to an LLM.
FLAG_ROLL_NUMBER = "roll_number"
FLAG_STUDENT_NAME = "student_name"
FLAG_GRADED = "graded_answers"
FLAG_EMAIL = "email_address"
FLAG_UNCHECKED_SCAN = "unchecked_scan"  # scanned pages could not be checked
FLAG_ARCHIVE = "archive_not_opened"
FLAG_UNREADABLE = "unreadable"


@dataclass(frozen=True)
class FolderRef:
    folder_id: str
    resource_key: str | None = None


@dataclass(frozen=True)
class Course:
    code: str
    name: str
    folders: tuple[FolderRef, ...]


@dataclass(frozen=True)
class RemoteFile:
    """A file found in Drive. For a shortcut, the fields describe the target."""

    drive_id: str
    name: str
    path: str  # "/"-separated, from the root folder's name down to the file name
    mime_type: str
    modified_time: str  # RFC 3339 text exactly as Drive returns it
    size: int | None = None
    md5: str | None = None  # absent for Google Docs and Slides
    resource_key: str | None = None


@dataclass(frozen=True)
class Problem:
    """Something that could not be listed or downloaded."""

    drive_id: str
    path: str
    reason: str  # short code such as "no_access" or "export_too_large"
    detail: str = ""


@dataclass
class CrawlResult:
    files: list[RemoteFile] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    complete: bool = True  # False if any folder could not be fully listed


@dataclass
class Document:
    """A file as recorded in the local database."""

    course_code: str
    drive_id: str
    name: str
    path: str
    mime_type: str
    modified_time: str
    size: int | None = None
    md5: str | None = None
    resource_key: str | None = None
    status: str = PENDING
    local_path: str | None = None  # relative to the data folder, "/"-separated
    sha256: str | None = None  # hash of the local copy
    downloaded_md5: str | None = None
    downloaded_modified_time: str | None = None

    def is_current(self) -> bool:
        """True if the local copy matches the version now in Drive."""
        if self.status != DOWNLOADED or not self.local_path:
            return False
        if self.md5:
            return self.md5 == self.downloaded_md5
        return self.modified_time == self.downloaded_modified_time


@dataclass
class Analysis:
    """Content checks on one downloaded file."""

    drive_id: str
    sha256: str
    readable: bool
    page_count: int | None = None
    is_scan: bool = False
    duplicate_of: str | None = None  # Drive ID of the copy that is kept
    near_duplicates: list[tuple[str, float]] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    error: str = ""


@dataclass
class Label:
    drive_id: str
    doc_type: str  # one of DOC_TYPES
    exam_type: str  # one of EXAM_TYPES
    year: str = ""  # first calendar year of the academic year, "2025" for 2025-26
    confidence: float = 0.0  # 0 to 1
    source: str = "rules"  # "rules" or "llm"
    reason: str = ""  # why the label was chosen, shown to the owner
