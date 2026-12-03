"""Evaluate the doubt chat (Phase 3), our own code.

Questions come from two files the owner checks:

- CE361_questions.csv: retrieval questions with the pages that answer them;
- CE361_answer_questions.csv: answerable questions (pages and key points of a
  good answer) and unanswerable ones (not in the material).

Every question goes to a fixed half, "tune" or "report", decided by a hash of
its text, so nobody can move questions between halves. The refusal threshold is
chosen on the tune half only, and every figure is reported on the report half.

Measures, for dense, hybrid and hybrid+rerank search:
- recall@k: share of questions with a right page among the top k passages;
- MRR: mean of 1 / rank of the first right passage (0 if none in the top k);
- refusal accuracy: share of answer-set questions where the decision to answer
  or refuse was right, with the threshold tuned on the other half.

Faithfulness needs generated answers, so it is measured only when the LLM is
allowed: answers go to a CSV that the owner grades.
"""

import csv
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from preppath import config
from preppath.chat.chat import ANSWER, Chat
from preppath.chat.search import MODES, RERANKED, support_score
from preppath.index import compare

TUNE, REPORT = "tune", "report"
ANSWER_COLUMNS = ("question", "answerable", "file", "pages", "also", "key_points", "kind")
GRADE_COLUMNS = ("question", "answer", "sources", "key_points", "faithful", "notes")


class EvalFileError(ValueError):
    """A question file is missing or has a bad row."""


@dataclass(frozen=True)
class Item:
    text: str
    answerable: bool
    places: tuple[tuple[str, tuple[int, ...]], ...] = ()  # (file, pages) that answer it
    key_points: str = ""
    kind: str = ""
    retrieval_only: bool = False  # from the retrieval file: not used for refusal

    @property
    def half(self) -> str:
        return split(self.text)


@dataclass
class ModeResult:
    mode: str
    recall: float
    mrr: float
    retrieval_questions: int
    threshold: float | None
    refusal_accuracy: float | None
    refusal_questions: int
    wrongly_refused: list[str] = field(default_factory=list)
    wrongly_answered: list[str] = field(default_factory=list)
    tune_accuracy: float | None = None
    app_threshold: float | None = None  # config.REFUSAL_THRESHOLDS: what the app uses
    app_accuracy: float | None = None  # on the report half, with app_threshold
    app_mistakes: list[str] = field(default_factory=list)


def split(text: str) -> str:
    digest = hashlib.sha1(" ".join(text.lower().split()).encode("utf-8")).hexdigest()
    return TUNE if int(digest, 16) % 2 == 0 else REPORT


# ----------------------------------------------------------------- loading


def answer_questions_path(course_code: str, data_dir: Path = config.DATA_DIR) -> Path:
    return data_dir / config.EVAL_DIR.name / f"{course_code}_answer_questions.csv"


def load_items(retrieval_csv: Path, answer_csv: Path) -> list[Item]:
    try:
        retrieval = compare.load_questions(retrieval_csv)
    except compare.QuestionFileError as error:
        raise EvalFileError(str(error)) from None
    items = [Item(q.text, True, q.answers, retrieval_only=True) for q in retrieval]
    return items + load_answer_items(answer_csv)


def load_answer_items(path: Path) -> list[Item]:
    path = Path(path)
    if not path.is_file():
        raise EvalFileError(f"No question file at {path}.")
    with open(path, encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise EvalFileError(f"{path} has no questions.")
    missing = [c for c in ANSWER_COLUMNS if c not in rows[0]]
    if missing:
        raise EvalFileError(f"{path}: missing column(s): {', '.join(missing)}.")
    items = []
    for number, row in enumerate(rows, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}

        def bad(problem: str, number=number) -> EvalFileError:
            return EvalFileError(f"{path.name}, row {number}: {problem}")

        if not row["question"] or row.get("check", "").lower() == "drop":
            continue  # empty, or left out by the owner
        answerable = row["answerable"].lower()
        if answerable not in ("yes", "no"):
            raise bad("answerable must be yes or no.")
        places = ()
        if answerable == "yes":
            if not row["file"]:
                raise bad("an answerable question needs the file that answers it.")
            places = ((row["file"], compare.parse_pages(row["pages"], bad)),
                      *compare.parse_also(row["also"], bad))
        items.append(Item(row["question"], answerable == "yes", places,
                          row["key_points"], row["kind"]))
    return items


# ----------------------------------------------------------------- scoring


def first_right_rank(passages, item: Item) -> int | None:
    for rank, p in enumerate(passages, start=1):
        if any(p.path == file and p.page in pages for file, pages in item.places):
            return rank
    return None


def tune_threshold(scored: list[tuple[float | None, bool]]) -> tuple[float | None, float]:
    """The threshold with the best accuracy on (support, answerable) pairs.

    Candidates are midpoints between neighbouring scores. If several tie, the
    middle one is taken, so the choice is not pushed against either side.
    """
    if not scored:
        return None, 0.0
    values = sorted({s for s, _ in scored if s is not None})
    if not values:
        return None, 0.0
    candidates = [values[0] - 1.0]
    candidates += [(a + b) / 2 for a, b in zip(values, values[1:])]
    candidates.append(values[-1] + 1.0)
    accuracy = {t: _accuracy(scored, t) for t in candidates}
    best = max(accuracy.values())
    tied = [t for t in candidates if accuracy[t] == best]
    return tied[len(tied) // 2], best


def _accuracy(scored, threshold) -> float:
    right = sum((s is not None and s >= threshold) == answerable for s, answerable in scored)
    return right / len(scored)


def evaluate(searcher, course_code: str, items: list[Item], progress=None) -> list[ModeResult]:
    say = progress or (lambda message: None)
    k = config.ANSWER_PASSAGES
    results = []
    for mode in MODES:
        say(f"{mode}: searching {len(items)} questions")
        runs = [(item, searcher.search(item.text, course_code, mode, limit=k)) for item in items]
        report = [(i, p) for i, p in runs if i.half == REPORT]

        ranks = [first_right_rank(p, i) for i, p in report if i.places]
        recall = sum(r is not None for r in ranks) / len(ranks) if ranks else 0.0
        mrr = sum(1 / r for r in ranks if r) / len(ranks) if ranks else 0.0

        refusal = [(i, support_score(p, mode)) for i, p in runs if not i.retrieval_only]
        tune = [(s, i.answerable) for i, s in refusal if i.half == TUNE]
        threshold, tune_accuracy = tune_threshold(tune)
        shown = [(i, s) for i, s in refusal if i.half == REPORT]
        decided = [(i, s is not None and threshold is not None and s >= threshold)
                   for i, s in shown]
        accuracy = (sum(answered == i.answerable for i, answered in decided) / len(decided)
                    if decided else None)
        app_threshold = config.REFUSAL_THRESHOLDS.get(mode)
        app = [(i, s is not None and app_threshold is not None and s >= app_threshold) for i, s in shown]
        app_wrong = [i.text for i, answered in app if answered != i.answerable]
        results.append(ModeResult(
            mode, recall, mrr, len(ranks), threshold, accuracy, len(decided),
            wrongly_refused=[i.text for i, answered in decided if i.answerable and not answered],
            wrongly_answered=[i.text for i, answered in decided if answered and not i.answerable],
            tune_accuracy=tune_accuracy,
            app_threshold=app_threshold,
            app_accuracy=(len(app) - len(app_wrong)) / len(app) if app else None,
            app_mistakes=app_wrong,
        ))
    return results


def write_answers_for_grading(chat: Chat, items: list[Item], path: Path) -> int:
    """Generate answers to the report half's answerable questions for the owner
    to grade. Only called when the LLM is allowed. Never overwrites grades."""
    path = Path(path)
    if path.exists():
        raise EvalFileError(f"{path} exists; grade it, or move it away to make a new one.")
    rows = []
    for item in items:
        if item.retrieval_only or not item.answerable or item.half != REPORT:
            continue
        reply = chat.reply(item.text)
        sources = "; ".join(p.source for p in reply.passages) if reply.kind == ANSWER else ""
        rows.append({"question": item.text, "answer": f"[{reply.kind}] {reply.text}",
                     "sources": sources, "key_points": item.key_points,
                     "faithful": "", "notes": ""})
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=GRADE_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def read_grades(path: Path) -> tuple[int, int] | None:
    """(faithful, graded) from the owner's grades, or None if none yet."""
    path = Path(path)
    if not path.is_file():
        return None
    with open(path, encoding="utf-8-sig", newline="") as file:
        grades = [row.get("faithful", "").strip().lower() for row in csv.DictReader(file)]
    graded = [g for g in grades if g in ("yes", "no")]
    return (graded.count("yes"), len(graded)) if graded else None


def format_report(course_code: str, items: list[Item], results: list[ModeResult],
                  grades: tuple[int, int] | None) -> str:
    report = [i for i in items if i.half == REPORT]
    answer_set = [i for i in report if not i.retrieval_only]
    k = config.ANSWER_PASSAGES
    lines = [
        f"# Doubt chat evaluation: {course_code}",
        "",
        f"- Questions: {len(items)} ({sum(i.retrieval_only for i in items)} retrieval, "
        f"{sum(not i.retrieval_only and i.answerable for i in items)} answerable, "
        f"{sum(not i.answerable for i in items)} unanswerable).",
        f"- Every figure is on the report half: {len(report)} questions "
        f"({len(answer_set)} of them in the answer set). The refusal threshold was "
        "tuned on the other half.",
        f"- Recall@{k}: share of questions with a right page in the top {k}. "
        f"MRR: mean of 1/rank of the first right page (0 if none).",
        "- Refusal accuracy: share of answer-set questions where answering or "
        "refusing was right. The score checked is the reranker's for "
        "hybrid+rerank, and the best dense cosine similarity otherwise.",
        "- At the app's threshold: refusal accuracy on the same questions with the "
        "threshold the app uses (config.REFUSAL_THRESHOLDS), not tuned on this course.",
        "",
        f"| Search | Recall@{k} | MRR | Refusal threshold | Refusal accuracy (tune half) "
        "| Refusal accuracy | Wrongly refused | Wrongly answered | At the app's threshold |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        threshold = "-" if r.threshold is None else f"{r.threshold:.3f}"
        accuracy = "-" if r.refusal_accuracy is None else f"{r.refusal_accuracy:.0%}"
        tuned = "-" if r.tune_accuracy is None else f"{r.tune_accuracy:.0%}"
        app = ("-" if r.app_accuracy is None or r.app_threshold is None
               else f"{r.app_accuracy:.0%} ({r.app_threshold:.3f})")
        lines.append(
            f"| {r.mode} | {r.recall:.0%} ({r.retrieval_questions} q) | {r.mrr:.3f} "
            f"| {threshold} | {tuned} | {accuracy} ({r.refusal_questions} q) "
            f"| {len(r.wrongly_refused)} | {len(r.wrongly_answered)} | {app} |"
        )
    if answer_set:
        lines += ["", f"> With {len(answer_set)} answer-set questions, one question is "
                  f"worth {100 / len(answer_set):.1f} points of refusal accuracy. "
                  "Small differences are noise."]
    lines += ["", "## Faithfulness", ""]
    if grades:
        lines.append(f"- {grades[0]} of {grades[1]} graded answers were faithful "
                     f"({grades[0] / grades[1]:.0%}), graded by the owner.")
    else:
        lines.append("- Not graded yet: the run writes answers to grade when the LLM is allowed "
                     "(config.LLM_ALLOWED); the owner fills the `faithful` column.")
    for r in results:
        if r.wrongly_refused or r.wrongly_answered:
            lines += ["", f"## Mistakes: {r.mode}", ""]
            lines += [f"- Refused, but answerable: {_cell(t)}" for t in r.wrongly_refused]
            lines += [f"- Answered, but not in the material: {_cell(t)}"
                      for t in r.wrongly_answered]
    for r in results:
        if r.app_mistakes:
            lines += ["", f"## Mistakes at the app's threshold: {r.mode}", ""]
            lines += [f"- {_cell(t)}" for t in r.app_mistakes]
    return "\n".join(lines) + "\n"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def best_threshold(results: list[ModeResult], mode: str = RERANKED) -> float | None:
    return next((r.threshold for r in results if r.mode == mode), None)
