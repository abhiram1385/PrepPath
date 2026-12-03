"""One course from Drive to the cloud index, in order, resuming after a stop (Phase 9).

The steps are fetch (Drive, checks, labels), review (the owner approves files),
index (parse, chunk, embed on the laptop) and upload (approved files to Qdrant
Cloud). Each step is already incremental: a rerun skips files it has done. This
module only runs them in order, remembers where a run stopped, and writes one
report of every problem.

A step returns a StepResult; it may be "waiting" (the owner must act, e.g.
review files) instead of "done". An exception fails the step. The state file
records each step as it starts and ends, so after a failure, a wait or a killed
process the next run starts again at that step; earlier steps are not repeated.
"""

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

STEPS = ("fetch", "review", "index", "upload")
DONE, WAITING, FAILED, RUNNING = "done", "waiting", "failed", "running"
TITLES = {"fetch": "Fetch from Drive and check", "review": "Owner's review",
          "index": "Parse, chunk and index", "upload": "Upload to the cloud index"}


@dataclass
class StepResult:
    status: str  # DONE or WAITING
    summary: list[str] = field(default_factory=list)  # short lines for the report
    problems: list[tuple[str, str]] = field(default_factory=list)  # (file, what went wrong)
    next_action: str = ""  # what the owner should do when waiting


@dataclass
class StepRecord:
    status: str
    started: str
    finished: str = ""
    summary: list[str] = field(default_factory=list)
    problems: list[list[str]] = field(default_factory=list)
    next_action: str = ""
    earlier: bool = False  # carried over from an earlier run, not run now


@dataclass
class RunState:
    course: str
    started: str
    first_step: str
    steps: dict[str, StepRecord] = field(default_factory=dict)
    stopped_at: str = ""  # the step a rerun starts at; "" when the whole run finished
    finished: str = ""

    @property
    def complete(self) -> bool:
        return not self.stopped_at


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_state(path: Path) -> RunState | None:
    path = Path(path)
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    data["steps"] = {name: StepRecord(**record) for name, record in data["steps"].items()}
    return RunState(**data)


def save_state(state: RunState, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(state), indent=2, ensure_ascii=False), encoding="utf-8")


def resume_point(previous: RunState | None) -> str:
    """Where a new run starts: the step the last run stopped at, else the beginning."""
    if previous is None or previous.complete or previous.stopped_at not in STEPS:
        return STEPS[0]
    return previous.stopped_at


def run(course: str, steps: dict[str, Callable[[], StepResult]], state_file: Path,
        start: str | None = None, on_step: Callable[[str, StepRecord], None] | None = None) -> RunState:
    """Run the steps in order from `start` (default: where the last run stopped).

    `steps` maps each name in STEPS to a function. Stops at the first step that
    fails or waits; the state file then says where the next run starts.
    on_step(name, record) is called when a step ends, e.g. to print it.
    """
    previous = load_state(state_file)
    first = start or resume_point(previous)
    if first not in STEPS:
        raise ValueError(f"Unknown step {first!r}; the steps are {', '.join(STEPS)}.")
    state = RunState(course, now(), first)
    for name in STEPS[: STEPS.index(first)]:  # earlier steps of the last run still count
        if previous and name in previous.steps:
            state.steps[name] = StepRecord(**{**asdict(previous.steps[name]), "earlier": True})
    for name in STEPS[STEPS.index(first):]:
        state.steps[name] = StepRecord(RUNNING, now())
        state.stopped_at = name  # if the process dies here, the next run starts here
        save_state(state, state_file)
        try:
            result = steps[name]()
        except Exception as error:  # the step failed: record why and stop
            record = StepRecord(FAILED, state.steps[name].started, now(),
                                summary=[f"Stopped: {type(error).__name__}: {error}"])
        else:
            record = StepRecord(result.status, state.steps[name].started, now(), list(result.summary),
                                [list(p) for p in result.problems], result.next_action)
        state.steps[name] = record
        if on_step:
            on_step(name, record)
        if record.status != DONE:
            save_state(state, state_file)
            return state
    state.stopped_at, state.finished = "", now()
    save_state(state, state_file)
    return state


def report(state: RunState) -> str:
    """The run as Markdown: each step's result, every problem, and what to do next."""
    lines = [f"# Pipeline run: {state.course}", "",
             f"- Started {state.started} at step **{state.first_step}**"
             + (f"; finished {state.finished}." if state.finished else ".")]
    if state.complete:
        lines.append("- Every step is done.")
    else:
        lines.append(f"- Stopped at **{state.stopped_at}** ({state.steps[state.stopped_at].status}); "
                     "the next run starts there.")
    for name in STEPS:
        record = state.steps.get(name)
        if record is None:
            lines += ["", f"## {TITLES[name]}", "", "- Not reached."]
            continue
        lines += ["", f"## {TITLES[name]}: {record.status}" + (" (in an earlier run)" if record.earlier else ""), ""]
        lines += [f"- {line}" for line in record.summary]
        if record.next_action:
            lines.append(f"- **Next:** {record.next_action}")
        if record.problems:
            lines += ["", f"Problems ({len(record.problems)}):", ""]
            lines += [f"- {path}: {what}" for path, what in record.problems]
    return "\n".join(lines) + "\n"
