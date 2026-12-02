"""A tiny stand-in embedder: word counts, so tests are fast and need no model."""

import hashlib
import math
import re

from preppath.index.embed import SparseVector


def _word_ids(text):
    counts = {}
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        index = int(hashlib.md5(word.encode()).hexdigest(), 16) % 10_000
        counts[index] = counts.get(index, 0) + 1
    return counts


class FakeEmbedder:
    dense_model = "test/fake-dense"
    sparse_model = "test/fake-sparse"
    dense_size = 16

    def __init__(self):
        self.embedded = 0  # how many texts were embedded, to check nothing is redone

    def dense(self, texts):
        self.embedded += len(texts)
        return [self.dense_query(t) for t in texts]

    def sparse(self, texts):
        return [self.sparse_query(t) for t in texts]

    def dense_query(self, text):
        vector = [0.0] * self.dense_size
        for index, count in _word_ids(text).items():
            vector[index % self.dense_size] += count
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector] if any(vector) else [1.0] + [0.0] * 15

    def sparse_query(self, text):
        counts = _word_ids(text)
        return SparseVector(list(counts), [float(c) for c in counts.values()])
