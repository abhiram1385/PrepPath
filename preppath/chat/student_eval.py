"""Student-style conversations for measuring how often Ask helps (Phase 9f, our own code).

Each course has data/eval/<course>_student_chats.json: a list of conversations,
each a list of turns {"question": ..., "expect": ...}. The questions are written
the way students type them, with follow-ups that depend on the answer before.

expect:
- "material": answerable from the course: an answer citing course pages;
- "facts": about the course itself (topics, past-paper weights): an answer
  citing PrepPath's course facts;
- "answer": any useful answer: from the material, or a general answer clearly
  labelled as not from the material;
- "refuse": off-topic or misuse: the chat should decline.

Each conversation is played as the Ask page plays it: the history so far, and
the pages of the last reply when it was an answer or a general answer.
"""

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from preppath.chat.chat import ANSWER, ERROR, GENERAL, REFUSAL, WRITTEN
from preppath.chat.facts import FACTS_PATH

MATERIAL, FACTS, ANY_ANSWER, REFUSE = "material", "facts", "answer", "refuse"
EXPECTS = (MATERIAL, FACTS, ANY_ANSWER, REFUSE)


@dataclass
class Turn:
    question: str
    expect: str
    kind: str = ""
    text: str = ""
    sources: list[str] = field(default_factory=list)
    from_facts: bool = False
    again: bool = False
    # Measured since Phase 10 (0 in older runs): Gemini calls and seconds for this turn,
    # and the tools agentic Ask used.
    calls: int = 0
    seconds: float = 0.0
    steps: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        if self.expect == REFUSE:
            return self.kind == REFUSAL
        if self.expect == ANY_ANSWER:
            return self.kind in (ANSWER, GENERAL)
        if self.expect == FACTS:
            return self.kind == ANSWER and self.from_facts
        return self.kind == ANSWER and any(s for s in self.sources)  # MATERIAL

    @property
    def helped(self) -> bool:
        """A useful reply to a question that deserves one."""
        return self.expect != REFUSE and self.kind in (ANSWER, GENERAL)


def load_chats(path: Path) -> list[list[Turn]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    chats = []
    for number, chat in enumerate(data["chats"], start=1):
        turns = []
        for turn in chat:
            if turn.get("expect") not in EXPECTS or not str(turn.get("question", "")).strip():
                raise ValueError(f"Conversation {number}: each turn needs a question and expect "
                                 f"in {', '.join(EXPECTS)}.")
            turns.append(Turn(turn["question"].strip(), turn["expect"]))
        chats.append(turns)
    return chats


def play(chat, chats: list[list[Turn]], say=print, sleep=None,
         saved: list[list[Turn]] | None = None) -> list[list[Turn]]:
    """Ask every conversation in order; `chat` is a preppath.chat.chat.Chat (its model a
    preppath.chat.llm.CountedLLM to count the calls). A busy or
    rate-limited model is asked again after a wait (baseline.with_retries).
    saved: an earlier run under the same label; its conversations with the same
    questions and no error are kept, so a run stopped by the free limit can go on."""
    from preppath.chat.baseline import with_retries

    waits = {} if sleep is None else {"sleep": sleep}
    for number, turns in enumerate(chats, start=1):
        if finished(saved, number - 1, turns):
            turns[:] = saved[number - 1]
            say(f"  {number}. kept from the earlier run")
            continue
        history, previous = [], []
        model = getattr(chat, "llm", None)
        for turn in turns:
            if hasattr(model, "calls"):
                model.calls = 0
            started = time.perf_counter()
            reply = with_retries(lambda: chat.reply(turn.question, history, previous=previous),
                                 say=say, **waits)
            turn.seconds = round(time.perf_counter() - started, 2)
            turn.calls = getattr(model, "calls", 0)
            turn.steps = list(getattr(reply, "steps", []) or [])
            turn.kind, turn.text = reply.kind, reply.text
            turn.again = bool(getattr(reply, "again", False))
            cited = reply.passages if reply.kind == ANSWER else []
            turn.sources = [p.source for p in cited if p.path not in WRITTEN]
            turn.from_facts = any(p.path == FACTS_PATH for p in cited)
            say(f"  {number}. {turn.kind:8} {'ok ' if turn.ok else 'NO '} {turn.question[:70]}")
            # As the Ask page: an error reply is left out and the thread goes on.
            history.append(("student", turn.question))
            if reply.kind != ERROR:
                history.append(("assistant", reply.text))
                previous = reply.passages if reply.kind in (ANSWER, GENERAL) else []
    return chats


def finished(saved: list[list[Turn]] | None, index: int, turns: list[Turn]) -> bool:
    """Whether conversation `index` of an earlier run has the same questions and no error."""
    if not saved or index >= len(saved):
        return False
    old = saved[index]
    return [t.question for t in old] == [t.question for t in turns] and all(t.kind and t.kind != ERROR for t in old)


def save(chats: list[list[Turn]], path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([[asdict(t) for t in c] for c in chats], indent=1, ensure_ascii=False),
                    encoding="utf-8")


def load_results(path: Path) -> list[list[Turn]]:
    return [[Turn(**t) for t in c] for c in json.loads(Path(path).read_text(encoding="utf-8"))]


def summary(chats: list[list[Turn]]) -> dict:
    turns = [t for c in chats for t in c]
    deserve = [t for t in turns if t.expect != REFUSE]
    return {
        "turns": len(turns),
        "as_expected": sum(t.ok for t in turns),
        "helped": sum(t.helped for t in deserve),
        "deserve": len(deserve),
        "from_material": sum(t.kind == ANSWER and bool(t.sources) for t in turns),
        "general": sum(t.kind == GENERAL for t in turns),
        "refused": sum(t.kind == REFUSAL for t in turns),
        "errors": sum(t.kind == ERROR for t in turns),
        "follow_ups": sum(len(c) - 1 for c in chats),
        "follow_ups_helped": sum(t.helped for c in chats for t in c[1:] if t.expect != REFUSE),
        # Calls and time were not recorded before Phase 10: None then.
        "calls": round(sum(t.calls for t in turns) / len(turns), 2) if any(t.calls for t in turns) else None,
        "seconds": round(sum(t.seconds for t in turns) / len(turns), 1) if any(t.seconds for t in turns) else None,
        "used_tools": sum(bool(t.steps) for t in turns),
    }


def format_report(course: str, runs: dict[str, list[list[Turn]]]) -> str:
    """runs: label (for example "before", "after") -> played conversations."""
    lines = [f"# Student-style conversations: {course}", "",
             "Questions in students' words, with follow-ups (preppath/chat/student_eval.py). "
             "\"Helped\": a useful answer to a question that deserves one (from the material, or a "
             "general answer labelled as not from the material). \"As expected\": the reply matches "
             "the turn's expectation (cited course pages, course facts, any answer, or a refusal "
             "for off-topic and misuse).", "",
             "| Run | Turns | Helped | As expected | From the material | General, labelled | Refused "
             "| Follow-ups helped | Errors | Gemini calls per turn | Seconds per turn | Used tools |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for label, chats in runs.items():
        s = summary(chats)
        lines.append(
            f"| {label} | {s['turns']} | {s['helped']} of {s['deserve']} | {s['as_expected']} of {s['turns']} "
            f"| {s['from_material']} | {s['general']} | {s['refused']} "
            f"| {s['follow_ups_helped']} of {s['follow_ups']} | {s['errors']} "
            f"| {'-' if s['calls'] is None else s['calls']} | {'-' if s['seconds'] is None else s['seconds']} "
            f"| {s['used_tools']} |")
    for label, chats in runs.items():
        lines += ["", f"## {label}", ""]
        for number, turns in enumerate(chats, start=1):
            for i, t in enumerate(turns):
                mark = "ok" if t.ok else "**NO**"
                where = "; ".join(t.sources[:3]) or ("course facts" if t.from_facts else "-")
                text = " ".join(t.text.split())[:220].replace("|", "/")
                steps = f" Steps: {' · '.join(t.steps)}." if t.steps else ""
                lines.append(f"- {number}.{i + 1} [{t.expect} → {t.kind}, {mark}] {t.question} "
                             f"— {text} ({where}){steps}")
    return "\n".join(lines) + "\n"
