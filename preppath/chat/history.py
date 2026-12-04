"""Saved Ask chats (2026-12-05): the page's messages to and from plain JSON.

A message on the Ask page is a dict: a student's question ({"role": "student", "text",
"label"}) or a reply ({"role": "assistant", "text", "reply": Reply, "question",
"level", "reported"}). Saved, a reply keeps its kind, text, sources, suggestions and
the tools it used (agentic Ask's steps).
Only the last reply keeps its pages' text, which a follow-up question needs; older
replies keep where their pages are (file, page, Drive ID), enough to list the sources,
so a saved chat stays small.

Reading is forgiving: a missing or wrong field gives an empty value, never an error,
so a chat saved by an older version of PrepPath still opens.
"""

from preppath import config
from preppath.chat.chat import ERROR, Reply
from preppath.chat.facts import FACTS_PATH, FactsPassage
from preppath.chat.search import Passage
from preppath.chat.tools import PAST_PAPERS_PATH, PastPapersPassage

# Passages PrepPath wrote itself come back as their own kind, so they are named as
# before ("PrepPath course facts", "PrepPath past papers: …") with no Drive link.
WRITTEN = {FACTS_PATH: FactsPassage, PAST_PAPERS_PATH: PastPapersPassage}

PASSAGE_FIELDS = ("chunk_id", "path", "name", "page", "heading", "drive_id", "quality")


def title(messages: list[dict]) -> str:
    """The start of the chat's first question, on one line."""
    first = next((m["text"] for m in messages if m["role"] == "student"), "") or "Chat"
    first = " ".join(first.split())
    limit = config.CHAT_TITLE_CHARS
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


def to_saved(messages: list[dict]) -> list[dict]:
    """The messages as JSON-ready dicts (the last config.CHAT_SAVED_MESSAGES of them)."""
    kept = messages[-config.CHAT_SAVED_MESSAGES:]
    replies = [i for i, m in enumerate(kept) if m["role"] == "assistant" and m["reply"].kind != ERROR]
    last = replies[-1] if replies else None
    return [_saved(m, with_text=i == last) for i, m in enumerate(kept)]


def from_saved(rows) -> list[dict]:
    """The page's messages from a saved chat; rows that are not messages are left out."""
    messages = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("role") not in ("student", "assistant"):
            continue
        text = _text(row.get("text"))
        if row["role"] == "student":
            messages.append({"role": "student", "text": text, "label": row.get("label") or None})
            continue
        reply = Reply(
            kind=_text(row.get("kind")) or ERROR, text=text,
            passages=_passages(row.get("passages")),
            search_query=_text(row.get("search_query")),
            check_pages=_passages(row.get("check_pages")),
            again=row.get("again") is True,
            follow_ups=[q for q in row.get("follow_ups") or [] if isinstance(q, str)],
            steps=[step for step in row.get("steps") or [] if isinstance(step, str)],
        )
        level = row.get("level")
        messages.append({"role": "assistant", "text": text, "reply": reply,
                         "question": _text(row.get("question")),
                         "level": level if isinstance(level, int) else None,
                         "reported": row.get("reported") is True})
    return messages


def _saved(message: dict, with_text: bool) -> dict:
    if message["role"] == "student":
        return {"role": "student", "text": message["text"], "label": message.get("label")}
    reply: Reply = message["reply"]
    return {
        "role": "assistant", "text": reply.text, "kind": reply.kind,
        "question": message.get("question", ""), "level": message.get("level"),
        "reported": bool(message.get("reported")), "search_query": reply.search_query,
        "again": reply.again, "follow_ups": list(reply.follow_ups), "steps": list(reply.steps),
        "passages": [_passage(p, with_text) for p in reply.passages],
        "check_pages": [_passage(p, False) for p in reply.check_pages],
    }


def _passage(passage: Passage, with_text: bool) -> dict:
    row = {name: getattr(passage, name) for name in PASSAGE_FIELDS}
    row["text"] = passage.text if with_text else ""
    return row


def _passages(rows) -> list[Passage]:
    passages = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        page = row.get("page")
        kind = WRITTEN.get(_text(row.get("path")), Passage)
        passages.append(kind(
            chunk_id=_text(row.get("chunk_id")), path=_text(row.get("path")),
            name=_text(row.get("name")), page=page if isinstance(page, int) else 0,
            heading=_text(row.get("heading")), text=_text(row.get("text")),
            drive_id=_text(row.get("drive_id")),
            quality=[q for q in row.get("quality") or [] if isinstance(q, str)],
        ))
    return passages


def _text(value) -> str:
    return value if isinstance(value, str) else ""
