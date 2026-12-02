"""The ingestion steps in order, for one course.

Drive -> local copies -> content checks -> labels -> report and CSV files.
Nothing here sends anything to the cloud or to an LLM.
"""

from dataclasses import dataclass
from pathlib import Path

from preppath import config
from preppath.ingest import accuracy, review
from preppath.ingest.analyse import AnalysisSummary, analyse_course
from preppath.ingest.classify import classify_course
from preppath.ingest.crawler import crawl
from preppath.ingest.downloader import SyncSummary, sync
from preppath.ingest.models import Course
from preppath.ingest.report import build_report
from preppath.ingest.store import Store


@dataclass(frozen=True)
class CourseFiles:
    """Where one course's files live inside the data folder."""

    course_code: str
    data_dir: Path = config.DATA_DIR

    def _file(self, folder: Path, ending: str) -> Path:
        return self.data_dir / folder.name / f"{self.course_code}{ending}"

    @property
    def database(self) -> Path:
        return self.data_dir / config.INGEST_DB.name

    @property
    def text_cache(self) -> Path:
        return self.data_dir / config.TEXT_CACHE_DIR.name

    @property
    def review_csv(self) -> Path:
        return self._file(config.REVIEW_DIR, ".csv")

    @property
    def label_sheet(self) -> Path:
        return self._file(config.LABELS_DIR, "_hand_labels.csv")

    @property
    def report(self) -> Path:
        return self._file(config.REPORTS_DIR, ".md")

    @property
    def accuracy_report(self) -> Path:
        return self._file(config.REPORTS_DIR, "_accuracy.md")


@dataclass
class RunResult:
    sync: SyncSummary | None  # None when Drive was not contacted
    analysis: AnalysisSummary
    labelled_files: int
    sheet_rows: int


def run(
    store: Store, course: Course, files: CourseFiles, service=None
) -> RunResult:
    """Fetch new files (if a Drive service is given) and check everything.

    The review CSV is deliberately not written here: it shows the predictions,
    and the hand labels should be filled in without seeing them.
    """
    summary = None
    if service is not None:
        found = crawl(service, course.folders)
        summary = sync(service, store, course.code, found, files.data_dir)
    analysis = analyse_course(store, course.code, files.data_dir, files.text_cache)
    labels = classify_course(store, course.code, files.data_dir, files.text_cache)
    _write_text(files.report, build_report(store, course.code))
    rows = review.write_label_sheet(store, course.code, files.label_sheet)
    return RunResult(summary, analysis, len(labels), rows)


def write_review(store: Store, course_code: str, files: CourseFiles) -> int:
    """Write the review CSV, prefilled with the hand labels if there are any.

    Returns how many files had a hand label.
    """
    hand_labels = {}
    if files.label_sheet.exists():
        hand_labels = {
            drive_id: row
            for drive_id, row in review.load_label_sheet(files.label_sheet).items()
            if any(row[f].strip() for f in review.LABEL_FIELDS)
        }
    review.write_review_csv(store, course_code, files.review_csv, hand_labels)
    return len(hand_labels)


def measure_accuracy(
    store: Store, course_code: str, files: CourseFiles
) -> accuracy.AccuracyReport:
    result = accuracy.score(store, course_code, files.label_sheet)
    _write_text(files.accuracy_report, accuracy.format_report(result))
    return result


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
