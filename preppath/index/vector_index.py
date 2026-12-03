"""The search index in Qdrant: one collection per pair of embedding models.

Each chunk is one point with a dense and a sparse vector. Point IDs come from
the chunk content (see chunker.chunk_id), so syncing twice changes nothing,
and points whose chunk no longer exists are deleted.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from qdrant_client import QdrantClient, models

from preppath import config
from preppath.index.models import Chunk


@dataclass
class SyncResult:
    added: int
    removed: int
    kept: int


@dataclass
class Hit:
    chunk_id: str
    score: float
    payload: dict


def open_local(path: Path = config.QDRANT_LOCAL_DIR) -> QdrantClient:
    """Qdrant stored in a folder on this laptop. Only one process may open it."""
    Path(path).mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(path))


def open_cloud(url: str, api_key: str) -> QdrantClient:
    """Qdrant Cloud (the deployed app, and the upload from the laptop)."""
    return QdrantClient(url=url, api_key=api_key, timeout=config.QDRANT_CLOUD_TIMEOUT)


def collection_name(dense_model: str, sparse_model: str) -> str:
    def slug(model: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", model.split("/")[-1].lower()).strip("-")

    return f"{config.COLLECTION}__{slug(dense_model)}__{slug(sparse_model)}"


def ensure_collection(client: QdrantClient, name: str, dense_size: int) -> None:
    if client.collection_exists(name):
        size = client.get_collection(name).config.params.vectors[config.DENSE_VECTOR].size
        if size != dense_size:
            raise ValueError(f"Collection {name} holds {size}-number vectors, not {dense_size}.")
        return
    client.create_collection(
        name,
        vectors_config={
            config.DENSE_VECTOR: models.VectorParams(
                size=dense_size, distance=models.Distance.COSINE
            )
        },
        # BM25 needs Qdrant to weight rare words up (inverse document frequency).
        sparse_vectors_config={
            config.SPARSE_VECTOR: models.SparseVectorParams(modifier=models.Modifier.IDF)
        },
    )


def sync_course(
    client: QdrantClient, name: str, course_code: str, chunks: list[Chunk], embedder
) -> SyncResult:
    """Make the index hold exactly these chunks for the course."""
    ensure_collection(client, name, embedder.dense_size)
    existing = set(point_ids(client, name, course_code))
    wanted = {chunk.chunk_id for chunk in chunks}
    stale = sorted(existing - wanted)
    if stale:
        client.delete(name, points_selector=models.PointIdsList(points=stale))
    new = [chunk for chunk in chunks if chunk.chunk_id not in existing]
    for start in range(0, len(new), config.EMBED_BATCH):
        batch = new[start : start + config.EMBED_BATCH]
        texts = [chunk.embedding_text() for chunk in batch]
        dense, sparse = embedder.dense(texts), embedder.sparse(texts)
        client.upsert(
            name,
            points=[
                models.PointStruct(
                    id=chunk.chunk_id,
                    vector={
                        config.DENSE_VECTOR: d,
                        config.SPARSE_VECTOR: models.SparseVector(
                            indices=s.indices, values=s.values
                        ),
                    },
                    payload=chunk.payload(),
                )
                for chunk, d, s in zip(batch, dense, sparse)
            ],
        )
    return SyncResult(added=len(new), removed=len(stale), kept=len(wanted) - len(new))


def set_topic_ids(client: QdrantClient, name: str, course_code: str,
                  topic_ids: dict[str, list[str]]) -> int:
    """Write each chunk's topic IDs into its payload. Chunks not in this index
    (the cloud copy leaves some files out) are skipped. Returns points updated."""
    present = set(point_ids(client, name, course_code))
    groups: dict[tuple[str, ...], list[str]] = {}
    for chunk_id, topics in topic_ids.items():
        if chunk_id in present:
            groups.setdefault(tuple(topics), []).append(chunk_id)
    for topics, ids in groups.items():
        for start in range(0, len(ids), 500):
            client.set_payload(name, payload={"topic_ids": list(topics)},
                               points=ids[start : start + 500])
    return sum(len(ids) for ids in groups.values())


def course_codes(client: QdrantClient, name: str) -> set[str]:
    """Courses that have chunks in the index. The deployed app has no courses
    file (it holds Drive links and stays on the laptop), so the index says."""
    if not client.collection_exists(name):
        return set()
    codes, offset = set(), None
    while True:
        points, offset = client.scroll(name, limit=1000, offset=offset,
                                       with_payload=["course_code"], with_vectors=False)
        codes.update((p.payload or {}).get("course_code") for p in points)
        if offset is None:
            codes.discard(None)
            return codes


def point_ids(client: QdrantClient, name: str, course_code: str) -> list[str]:
    if not client.collection_exists(name):
        return []
    ids, offset = [], None
    while True:
        points, offset = client.scroll(
            name,
            scroll_filter=_course(course_code),
            limit=1000,
            offset=offset,
            with_payload=False,
        )
        ids += [str(point.id) for point in points]
        if offset is None:
            return ids


def search(
    client: QdrantClient,
    name: str,
    embedder,
    question: str,
    course_code: str,
    using: str,
    limit: int = config.SEARCH_LIMIT,
) -> list[Hit]:
    """One kind of search (dense or sparse). Combining them is done elsewhere."""
    if using == config.DENSE_VECTOR:
        query = embedder.dense_query(question)
    else:
        vector = embedder.sparse_query(question)
        query = models.SparseVector(indices=vector.indices, values=vector.values)
    points = client.query_points(
        name,
        query=query,
        using=using,
        query_filter=_course(course_code),
        limit=limit,
        with_payload=True,
    ).points
    return [Hit(str(p.id), p.score, p.payload or {}) for p in points]


def _course(course_code: str) -> models.Filter:
    return models.Filter(
        must=[models.FieldCondition(key="course_code", match=models.MatchValue(value=course_code))]
    )
