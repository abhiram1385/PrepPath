"""Dense (meaning) and sparse (keyword) embeddings, behind one small interface.

The same models must embed chunks and questions. Questions use each model's
query mode. FastEmbed adds no instruction for dense models, so the prefixes a
model card asks for come from config.DENSE_PREFIXES.

DenseModel and SparseModel each hold one model, so the model comparison can load
and measure them one at a time. FastEmbedder pairs one of each for the index.
"""

from dataclasses import dataclass
from pathlib import Path

from preppath import config


@dataclass
class SparseVector:
    indices: list[int]
    values: list[float]


class DenseModel:
    """One FastEmbed dense model (ONNX, CPU), with its model card's prefixes."""

    def __init__(self, model: str, cache_dir: Path = config.MODELS_DIR):
        from fastembed import TextEmbedding

        self.dense_model = model
        self._model = TextEmbedding(model, cache_dir=str(cache_dir))
        self.dense_size = _dense_size(model)
        self._query_prefix, self._passage_prefix = config.DENSE_PREFIXES.get(model, ("", ""))

    def dense(self, texts: list[str]) -> list[list[float]]:
        texts = [self._passage_prefix + text for text in texts]
        return [v.tolist() for v in self._model.passage_embed(texts, batch_size=config.EMBED_BATCH)]

    def dense_query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(self._query_prefix + text))).tolist()


class SparseModel:
    """One FastEmbed sparse (keyword) model."""

    def __init__(self, model: str, cache_dir: Path = config.MODELS_DIR):
        from fastembed import SparseTextEmbedding

        self.sparse_model = model
        self._model = SparseTextEmbedding(model, cache_dir=str(cache_dir))
        # Whether Qdrant must weight rare words up (IDF) for this model's scores.
        self.requires_idf = sparse_requires_idf(model)

    def sparse(self, texts: list[str]) -> list[SparseVector]:
        return [
            SparseVector(v.indices.tolist(), v.values.tolist())
            for v in self._model.passage_embed(texts, batch_size=config.EMBED_BATCH)
        ]

    def sparse_query(self, text: str) -> SparseVector:
        vector = next(iter(self._model.query_embed(text)))
        return SparseVector(vector.indices.tolist(), vector.values.tolist())


class FastEmbedder:
    """Embeddings computed on this machine with FastEmbed (ONNX, CPU)."""

    def __init__(
        self,
        dense_model: str = config.EMBEDDING_MODEL,
        sparse_model: str = config.SPARSE_MODEL,
        cache_dir: Path = config.MODELS_DIR,
    ):
        self.dense_model = dense_model
        self.sparse_model = sparse_model
        self._dense = DenseModel(dense_model, cache_dir)
        self._sparse = SparseModel(sparse_model, cache_dir)
        self.dense_size = self._dense.dense_size

    def dense(self, texts: list[str]) -> list[list[float]]:
        return self._dense.dense(texts)

    def sparse(self, texts: list[str]) -> list[SparseVector]:
        return self._sparse.sparse(texts)

    def dense_query(self, text: str) -> list[float]:
        return self._dense.dense_query(text)

    def sparse_query(self, text: str) -> SparseVector:
        return self._sparse.sparse_query(text)


def _dense_size(model: str) -> int:
    from fastembed import TextEmbedding

    for entry in TextEmbedding.list_supported_models():
        if entry["model"] == model:
            return entry["dim"]
    raise ValueError(f"FastEmbed does not support the model {model!r}.")


def sparse_requires_idf(model: str) -> bool:
    """True when FastEmbed lists the sparse model as needing IDF (BM25, miniCOIL)."""
    from fastembed import SparseTextEmbedding

    for entry in SparseTextEmbedding.list_supported_models():
        if entry["model"] == model:
            return bool(entry.get("requires_idf"))
    raise ValueError(f"FastEmbed does not support the sparse model {model!r}.")
