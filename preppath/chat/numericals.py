"""The numericals check (Phase 10b and 10f): does Ask reach the right number?

The questions are the course's approved generated numerical practice questions,
whose answers our own calculator checked (preppath/practice). Each is asked
through Ask on its own, as a student's first question. A reply is right if a
number in it is the expected answer within config.NUMERIC_TOLERANCE; "final
right" is stricter: the last number in the answer (before any "Beyond your course
material" paragraph) is the expected one. Both are reported, with the Gemini
calls and the time each answer took, so runs with the agent off and on (labels
such as "before" and "after") can be compared.

Each answer is saved the moment it arrives. A run stopped by Gemini's free limit
is started again later and goes on with the questions not yet answered; answers
that came back as errors are asked again.
"""

import json
import re
import time
from pathlib import Path

from preppath import config
from preppath.chat import citations, prompt
from preppath.chat.chat import ERROR
from preppath.files import replace_file
from preppath.practice import calc

# 1,234.5 or 0.335 or 3.2e-4, optionally "× 10^-4" after it, optionally a % sign. Not a
# digit inside a word or unit (cm3), nor a power (m^3/s, m}^3, ^{1.5}).
NUMBER = re.compile(
    r"(?<![\w.^])(?<!\^\{)(-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)"
    r"(?:\s*[x×*]\s*10\s*\^\s*\(?\s*([-+−]?\d+)\s*\)?)?"
    r"(\s*%)?"
)
LIMIT_SIGNS = ("free limit",)  # an LLMError text that means: stop for today


def load_questions(course_code: str, folder: Path = config.PRACTICE_DIR) -> list[dict]:
    """The course's published numerical questions with a checked answer."""
    from preppath.practice.publish import PublishedQuestions

    rows = PublishedQuestions(folder).questions(course_code) or []
    questions = []
    for row in rows:
        if row.get("type") != "numerical" or row.get("source") != "generated":
            continue
        try:
            answer = float(row["answer"])
        except (KeyError, TypeError, ValueError):
            continue
        questions.append({"question_id": row["question_id"], "topic": (row.get("topic_ids") or [""])[0],
                          "text": row["text"], "answer": answer, "unit": row.get("unit") or ""})
    return questions


FRACTION = re.compile(r"(?<![\w.^/])(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)(?![\w.^/])")


def numbers_in(text: str) -> list[float]:
    """The numbers in a reply, in order, without citation marks like [2]. A percentage
    gives its value as a fraction too (33.5% → 33.5 and 0.335), and a written fraction
    its value after its two numbers (1/500 → 1, 500 and 0.002)."""
    text = citations.MARK.sub(" ", text).replace("−", "-")
    found = []  # (position in the text, value)
    for match in NUMBER.finditer(text):
        value = float(match.group(1).replace(",", ""))
        if match.group(2):
            value *= 10 ** int(match.group(2).replace("−", "-"))
        found.append((match.start(), value))
        if match.group(3):
            found.append((match.start() + 0.5, value / 100))
    for match in FRACTION.finditer(text):
        if float(match.group(2)):
            found.append((match.end() - 0.5, float(match.group(1)) / float(match.group(2))))
    return [value for _, value in sorted(found, key=lambda item: item[0])]


def check(reply_text: str, expected: float) -> dict:
    """right: some number in the reply is the answer; final_right: the answer's last number is."""
    main = reply_text.split(prompt.BEYOND, 1)[0]
    numbers = numbers_in(main)
    right = any(calc.close(n, expected) for n in numbers)
    tail = numbers[-2:] if re.search(r"%\s*[^\d]*$", main.strip()) else numbers[-1:]
    final_right = any(calc.close(n, expected) for n in tail)
    return {"right": right, "final_right": final_right, "numbers": numbers[-6:]}


class CountingLLM:
    """The model, counting the calls one answer makes."""

    def __init__(self, llm):
        self.llm, self.calls = llm, 0

    def __getattr__(self, name):
        return getattr(self.llm, name)

    def complete(self, *args, **kwargs):
        self.calls += 1
        return self.llm.complete(*args, **kwargs)

    def stream(self, *args, **kwargs):
        self.calls += 1
        return self.llm.stream(*args, **kwargs)


def load_results(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {row["question_id"]: row for row in json.loads(path.read_text(encoding="utf-8"))}


def save_results(path: Path, results: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(list(results.values()), indent=1, ensure_ascii=False), encoding="utf-8")
    replace_file(temporary, path)


def limited(reply) -> bool:
    return reply.kind == ERROR and any(sign in reply.text for sign in LIMIT_SIGNS)


def run(chat, counter: CountingLLM, questions: list[dict], path: Path,
        pause: float | None = None, limit_waits=None, sleep=None, clock=time.perf_counter,
        progress=print) -> tuple[int, bool]:
    """Asks every question not yet answered, saving after each. Returns (asked, stopped by
    the free limit). A per-minute limit passes after a wait; if the question still hits
    the limit after every wait in limit_waits, the day's limit is taken as used up."""
    pause = config.EVAL_PAUSE_SECONDS if pause is None else pause
    limit_waits = config.EVAL_LIMIT_WAITS if limit_waits is None else limit_waits
    sleep = sleep or time.sleep
    results = load_results(path)
    todo = [q for q in questions if results.get(q["question_id"], {}).get("kind", ERROR) == ERROR]
    asked = 0
    for number, question in enumerate(todo, 1):
        if asked:
            sleep(pause)
        for wait in (*limit_waits, None):
            counter.calls = 0
            started = clock()
            reply = chat.reply(question["text"])
            seconds = round(clock() - started, 2)
            if not limited(reply) or wait is None:
                break
            progress(f"  Gemini's limit: waiting {wait} s")
            sleep(wait)
        asked += 1
        row = {**question, "kind": reply.kind, "reply": reply.text, "calls": counter.calls,
               "seconds": seconds, "steps": list(getattr(reply, "steps", []) or [])}
        if reply.kind != ERROR:
            row.update(check(reply.text, question["answer"]))
        results[question["question_id"]] = row
        save_results(path, results)
        mark = "error" if reply.kind == ERROR else ("right" if row["right"] else "WRONG")
        progress(f"  {number}/{len(todo)} {question['question_id']}: {mark} ({row['calls']} calls, {seconds} s)")
        if limited(reply):
            return asked, True
    return asked, False


def rescore(results: dict[str, dict]) -> dict[str, dict]:
    """Checks the saved answers again (no model calls), so a better number reader also
    applies to runs made before it."""
    for row in results.values():
        if row.get("kind") != ERROR:
            row.update(check(row["reply"], row["answer"]))
    return results


def summary(results: dict[str, dict]) -> dict:
    done = [r for r in results.values() if r.get("kind") != ERROR]
    count = len(done)
    return {
        "questions": len(results), "answered": count,
        "errors": len(results) - count,
        "right": sum(r["right"] for r in done),
        "final_right": sum(r["final_right"] for r in done),
        "calls": round(sum(r["calls"] for r in done) / count, 2) if count else 0,
        "seconds": round(sum(r["seconds"] for r in done) / count, 1) if count else 0,
        "used_tools": sum(bool(r.get("steps")) for r in done),
    }


def format_report(course: str, runs: dict[str, dict[str, dict]]) -> str:
    """runs: label -> results, in the order they were made."""
    lines = [f"# Numericals check: {course}", "",
             "Approved generated numerical questions (answers checked by our calculator), each asked "
             "through Ask as a first question. Right: a number in the answer matches within "
             f"{config.NUMERIC_TOLERANCE:.0%}. Final right: the answer's last number does.", "",
             "| Run | Answered | Right | Final right | Errors | Gemini calls per answer | Seconds per answer | Used tools |",
             "|---|---|---|---|---|---|---|---|"]
    for label, results in runs.items():
        s = summary(results)
        n = s["answered"] or 1
        lines.append(f"| {label} | {s['answered']} of {s['questions']} | {s['right']} ({s['right'] / n:.0%}) | "
                     f"{s['final_right']} ({s['final_right'] / n:.0%}) | {s['errors']} | {s['calls']} | "
                     f"{s['seconds']} | {s['used_tools']} |")
    for label, results in runs.items():
        wrong = [r for r in results.values() if r.get("kind") != ERROR and not r["right"]]
        lines += ["", f"## {label}: answers without the right number ({len(wrong)})", ""]
        for r in wrong:
            lines.append(f"- {r['question_id']}: expected {r['answer']:g} {r['unit']}; last numbers "
                         f"{', '.join(f'{n:g}' for n in r['numbers'])}")
    return "\n".join(lines) + "\n"
