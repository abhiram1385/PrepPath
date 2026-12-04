"""Invented course chunks in an in-memory index, and stand-in models."""

import re
import uuid

from qdrant_client import QdrantClient

from preppath.chat.llm import LLMError
from preppath.index import vector_index
from preppath.index.models import Chunk
from tests.index.fakes import FakeEmbedder

COLLECTION = "test_chunks"
COURSE = "XY101"

# (path, page, heading, text, quality)
PAGES = [
    ("XY101/infiltration.pdf", 3, "Horton's equation",
     "Horton's equation gives infiltration capacity decaying from f0 to fc with time.", []),
    ("XY101/infiltration.pdf", 4, "Phi index",
     "The phi index is the rainfall rate above which all rainfall becomes runoff.", ["ocr"]),
    ("XY101/groundwater.pdf", 1, "Aquifers",
     "A confined aquifer lies between two impermeable layers; an unconfined aquifer has a water table.", []),
    ("XY101/groundwater.pdf", 2, "Darcy's law",
     "Darcy's law: discharge per unit area equals hydraulic conductivity times hydraulic gradient.", []),
    ("XY101/evaporation.pdf", 1, "Pan evaporation",
     "A class A pan is 1220 mm in diameter and 255 mm deep; a pan coefficient converts pan evaporation to lake evaporation.", []),
]


def make_chunks(course=COURSE):
    return [
        Chunk(
            chunk_id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{course}/{path}/{page}")),
            course_code=course, drive_id="drive-" + path.split('/')[-1].removesuffix('.pdf'), sha256="h",
            path=path, name=path.split("/")[-1], page=page, position=i, heading=heading,
            text=text, doc_type="slides", exam_type="midsem", year="2024", quality=quality,
        )
        for i, (path, page, heading, text, quality) in enumerate(PAGES)
    ]


def make_index(extra_course_chunks=()):
    client = QdrantClient(":memory:")
    embedder = FakeEmbedder()
    vector_index.sync_course(client, COLLECTION, COURSE, make_chunks(), embedder)
    for course, chunks in extra_course_chunks:
        vector_index.sync_course(client, COLLECTION, course, chunks, embedder)
    return client, embedder


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


class FakeReranker:
    """Scores by shared words, minus 2, so unrelated passages score below 0."""

    def __init__(self):
        self.calls = []

    def scores(self, question, texts):
        self.calls.append((question, list(texts)))
        q = words(question)
        return [len(q & words(t)) - 2.0 for t in texts]


class FakeLLM:
    """Returns canned text and records what it was sent."""

    def __init__(self, answer="", rewrite="", fail=False):
        self.answer, self.rewrite, self.fail = answer, rewrite, fail
        self.sent = []

    def stream(self, system, prompt):
        self.sent.append((system, prompt))
        if self.fail:
            raise LLMError("The AI service failed (error 500). Try again.")
        for word in self.answer.split(" "):
            yield word + " "

    def complete(self, system, prompt):
        self.sent.append((system, prompt))
        if self.fail:
            raise LLMError("The AI service failed (error 500). Try again.")
        return self.rewrite


class FakeAgentLLM(FakeLLM):
    """A model that can call tools (agentic Ask). `turns` scripts each turn of an answer:
    a string is an answer (streamed word by word), a list is the tool calls of that
    turn ((name, args) pairs, or a string then pairs: text written before the calls),
    and an LLMError is raised. Records every session."""

    def __init__(self, turns=(), **kwargs):
        super().__init__(**kwargs)
        self.turns, self.sessions = list(turns), []

    def agent(self, system, prompt, tools):
        session = FakeSession(self, system, prompt, tools)
        self.sessions.append(session)
        return session


class FakeSession:
    def __init__(self, llm, system, prompt, tools):
        self.llm, self.system, self.prompt, self.tools = llm, system, prompt, tools
        self.calls, self.finals, self.responses = [], [], []

    def stream(self, final=False):
        from preppath.chat.llm import ToolCall

        self.finals.append(final)
        self.calls = []
        turn = self.llm.turns.pop(0) if self.llm.turns else "No more turns scripted."
        if isinstance(turn, LLMError):
            raise turn
        if isinstance(turn, str):
            for word in turn.split(" "):
                yield word + " "
            return
        for item in turn:
            if isinstance(item, str):
                yield item
            else:
                self.calls.append(ToolCall(*item))

    def respond(self, results):
        self.responses.append(results)
