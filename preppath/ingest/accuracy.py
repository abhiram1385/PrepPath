"""How often the rules agree with the owner's hand labels."""

from dataclasses import dataclass, field
from pathlib import Path

from preppath import config
from preppath.ingest.models import DOWNLOADED
from preppath.ingest.report import code
from preppath.ingest.review import LABEL_FIELDS, load_label_sheet, one_per_content
from preppath.ingest.store import Store


@dataclass
class FieldScore:
    correct: int = 0
    total: int = 0  # files where the owner filled in this field

    @property
    def accuracy(self) -> float | None:
        """Share correct, or None when there is nothing to measure."""
        return self.correct / self.total if self.total else None


@dataclass(frozen=True)
class Mistake:
    drive_id: str
    path: str
    field: str
    expected: str  # what the owner typed
    predicted: str
    reason: str  # why the rules chose their label


@dataclass
class AccuracyReport:
    course_code: str
    target: int  # config.LABEL_TARGET, or every distinct file if there are fewer
    labelled: int = 0  # files that were compared
    fields: dict[str, FieldScore] = field(
        default_factory=lambda: {name: FieldScore() for name in LABEL_FIELDS}
    )
    mistakes: list[Mistake] = field(default_factory=list)
    skipped_missing: int = 0  # labelled, but the file is not downloaded now
    skipped_unpredicted: int = 0  # labelled, but there is no rules prediction


def score(store: Store, course_code: str, sheet_path: Path) -> AccuracyReport:
    """Compare the filled cells of the label sheet with the saved rules labels."""
    rows = load_label_sheet(Path(sheet_path))
    present = {d.drive_id: d for d in store.documents(course_code, DOWNLOADED)}
    predictions = store.labels(course_code)
    distinct = len(one_per_content(present.values(), {}))
    report = AccuracyReport(course_code, min(config.LABEL_TARGET, distinct))

    for drive_id, row in sorted(rows.items(), key=lambda item: item[1]["path"]):
        filled = {name: row[name] for name in LABEL_FIELDS if row[name]}
        if not filled:
            continue
        if drive_id not in present:
            report.skipped_missing += 1
            continue
        label = predictions.get(drive_id)
        if label is None or label.source != "rules":
            report.skipped_unpredicted += 1
            continue
        report.labelled += 1
        for name, typed in filled.items():
            # "unknown" year in the sheet matches the rules' empty year.
            expected = "" if name == "year" and typed == "unknown" else typed
            predicted = getattr(label, name)
            report.fields[name].total += 1
            if predicted == expected:
                report.fields[name].correct += 1
            else:
                report.mistakes.append(
                    Mistake(
                        drive_id,
                        present[drive_id].path,
                        name,
                        typed,
                        predicted or "unknown",
                        label.reason,
                    )
                )
    return report


def format_report(report: AccuracyReport) -> str:
    """The accuracy report as Markdown."""
    lines = [
        f"# Classification accuracy: {report.course_code}",
        "",
        "Your hand labels compared with the rule-based predictions (not with the "
        "review CSV).",
        "",
        f"- Files compared: {report.labelled}",
        f"- Target: {report.target} (up to {config.LABEL_TARGET}, or every "
        "distinct downloaded file if there are fewer)",
    ]
    if report.skipped_missing:
        lines.append(
            f"- Labelled but not counted, file not downloaded now: "
            f"{report.skipped_missing}"
        )
    if report.skipped_unpredicted:
        lines.append(
            f"- Labelled but not counted, no rules prediction: "
            f"{report.skipped_unpredicted} (run classification again)"
        )
    if not report.labelled:
        lines += ["", "No usable hand labels yet, so there is no accuracy figure."]
        return "\n".join(lines) + "\n"
    if report.labelled < report.target:
        lines += [
            "",
            f"**Fewer than the target were labelled ({report.labelled} of "
            f"{report.target}), so treat these figures as preliminary.**",
        ]

    lines += ["", "| Field | Correct | Counted | Accuracy |", "|---|---|---|---|"]
    for name, result in report.fields.items():
        share = result.accuracy
        shown = "not labelled" if share is None else f"{share:.1%}"
        lines.append(f"| {name} | {result.correct} | {result.total} | {shown} |")
    lines += ["", "Only fields you filled in are counted."]

    lines += ["", f"## Mistakes ({len(report.mistakes)})", ""]
    if report.mistakes:
        lines += [
            "| File | Field | Your label | Predicted | Why the rules chose it |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {code(m.path)} | {m.field} | {m.expected} | {m.predicted} | "
            f"{code(m.reason)} |"
            for m in report.mistakes
        ]
    else:
        lines.append("None among the compared fields.")
    lines += [
        "",
        "If the rules are changed after looking at these mistakes, a new score on "
        "the same files no longer shows how well they do on unseen files.",
    ]
    return "\n".join(lines) + "\n"
