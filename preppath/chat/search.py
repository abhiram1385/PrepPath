"""Find the passages that best match a question (our own code).

Three setups, compared in the evaluation:

- dense: meaning search only;
- hybrid: meaning and keyword (BM25) search, fused by our reciprocal rank fusion;
- hybrid+rerank: the hybrid's best candidates, re-ordered by a cross-encoder,
  which reads the question and each passage together.

Only the student's course is searched.

The reranker reads the question and passages with symbols spelled out: slides
write "𝜙-index" (a mathematical italic phi), which it does not connect to a
student's "phi index".
"""

import unicodedata
from dataclasses import dataclass, field

from preppath import config
from preppath.index import vector_index
from preppath.index.fusion import rrf

DENSE, HYBRID, RERANKED = "dense", "hybrid", "hybrid+rerank"
MODES = (DENSE, HYBRID, RERANKED)


@dataclass
class Passage:
    """One chunk found for a question, with where it came from."""

    chunk_id: str
    path: str
    name: str
    page: int
    heading: str
    text: str
    drive_id: str
    quality: list[str] = field(default_factory=list)
    dense_score: float | None = None  # cosine similarity, if dense search found it
    rerank_score: float | None = None

    @property
    def link(self) -> str:
        """The file in Google Drive. The page number is shown next to the link."""
        return f"https://drive.google.com/file/d/{self.drive_id}/view"

    @property
    def source(self) -> str:
        return f"{self.name}, page {self.page}"

    def passage_text(self) -> str:
        return f"{self.heading}\n{self.text}" if self.heading else self.text


class Searcher:
    def __init__(self, client, collection: str, embedder, reranker=None):
        self.client = client
        self.collection = collection
        self.embedder = embedder
        self.reranker = reranker

    def search(
        self, question: str, course_code: str, mode: str = RERANKED,
        limit: int = config.ANSWER_PASSAGES,
    ) -> list[Passage]:
        if mode not in MODES:
            raise ValueError(f"Unknown search mode {mode!r}.")
        if mode == RERANKED and self.reranker is None:
            raise ValueError("The hybrid+rerank search needs a reranker.")
        dense = self._hits(question, course_code, config.DENSE_VECTOR)
        dense_scores = {hit.chunk_id: hit.score for hit in dense}
        payloads = {hit.chunk_id: hit.payload for hit in dense}
        if mode == DENSE:
            order = [hit.chunk_id for hit in dense]
        else:
            sparse = self._hits(question, course_code, config.SPARSE_VECTOR)
            payloads.update({hit.chunk_id: hit.payload for hit in sparse})
            fused = rrf([[h.chunk_id for h in dense], [h.chunk_id for h in sparse]])
            order = [chunk_id for chunk_id, _ in fused]

        passages = [
            _passage(chunk_id, payloads[chunk_id], dense_scores.get(chunk_id))
            for chunk_id in order
        ]
        if mode == RERANKED:
            candidates = passages[: config.RERANK_CANDIDATES]
            scores = self.reranker.scores(
                spell_out(question), [spell_out(p.passage_text()) for p in candidates])
            for passage, score in zip(candidates, scores):
                passage.rerank_score = float(score)
            # Python's sort is stable: equal scores keep the fused order.
            passages = sorted(candidates, key=lambda p: -p.rerank_score)
        return passages[:limit]

    def _hits(self, question, course_code, using):
        return vector_index.search(
            self.client, self.collection, self.embedder, question, course_code,
            using, limit=config.FUSION_PREFETCH,
        )


def spell_out(text: str) -> str:
    """NFKC-normalize text (math italic letters become plain ones) and write
    Greek letters as their names: "𝜙-index" becomes "phi-index"."""
    text = unicodedata.normalize("NFKC", text)
    out = ""
    for n, char in enumerate(text):
        name = _greek_name(char)
        if name is None:
            out += char
            continue
        if out[-1:].isalnum():
            out += " "
        out += name
        if text[n + 1 : n + 2].isalnum() and _greek_name(text[n + 1]) is None:
            out += " "
    return out


def _greek_name(char: str) -> str | None:
    # Only plain letters: "GREEK SMALL LETTER PHI", not "... WITH TONOS".
    name = unicodedata.name(char, "")
    for prefix in ("GREEK SMALL LETTER ", "GREEK CAPITAL LETTER "):
        rest = name.removeprefix(prefix)
        if rest != name and " " not in rest:
            return "lambda" if rest == "LAMDA" else rest.lower()  # Unicode spells it LAMDA
    if name == "GREEK SMALL LETTER FINAL SIGMA":
        return "sigma"
    return None


def _passage(chunk_id: str, payload: dict, dense_score: float | None) -> Passage:
    return Passage(
        chunk_id=chunk_id,
        path=payload.get("path", ""),
        name=payload.get("name", ""),
        page=int(payload.get("page", 0)),
        heading=payload.get("heading", ""),
        text=payload.get("text", ""),
        drive_id=payload.get("drive_id", ""),
        quality=list(payload.get("quality") or []),
        dense_score=dense_score,
    )


class Reranker:
    """FastEmbed's cross-encoder (ONNX, CPU). It scores (question, passage) pairs;
    a higher score means a better match. Scores are not probabilities."""

    def __init__(self, model: str = config.RERANKER_MODEL, cache_dir=config.MODELS_DIR):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.model = model
        self._model = TextCrossEncoder(model, cache_dir=str(cache_dir))

    def scores(self, question: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(s) for s in self._model.rerank(question, texts)]


def support_score(passages: list[Passage], mode: str) -> float | None:
    """How well the best passage matches: the number the refusal rule checks."""
    if mode == RERANKED:
        scores = [p.rerank_score for p in passages if p.rerank_score is not None]
    else:
        scores = [p.dense_score for p in passages if p.dense_score is not None]
    return max(scores) if scores else None


def is_supported(passages: list[Passage], mode: str, threshold: float | None = None) -> bool:
    """False means: refuse, the material does not seem to cover the question."""
    score = support_score(passages, mode)
    if threshold is None:
        threshold = config.REFUSAL_THRESHOLDS[mode]
    return score is not None and score >= threshold
