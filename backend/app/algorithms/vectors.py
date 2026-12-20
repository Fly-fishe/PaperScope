"""Dense vectors for chunks, sentences and documents.

The default model is latent semantic analysis (sublinear TF-IDF followed by a truncated SVD) fitted on
the project's own chunks. It runs offline without a model download, which keeps experiments
reproducible. It is a latent-space baseline, not a neural encoder; an OpenAI-compatible embedding
endpoint can be added behind the same interface.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds

from .text import stems

SEED = 13


@dataclass
class VectorModel:
    vocab: dict[str, int]
    idf: np.ndarray
    components: np.ndarray        # (k, |V|)
    chunk_ids: np.ndarray         # (n,)
    chunk_vectors: np.ndarray     # (n, k), unit length

    @property
    def dims(self) -> int:
        return int(self.components.shape[0])

    def tfidf(self, texts: list[str]) -> csr_matrix:
        data, rows, cols = [], [], []
        for i, text in enumerate(texts):
            counts = Counter(t for t in stems(text) if t in self.vocab)
            for term, count in counts.items():
                rows.append(i)
                cols.append(self.vocab[term])
                data.append((1 + np.log(count)) * self.idf[self.vocab[term]])
        matrix = csr_matrix((data, (rows, cols)), shape=(len(texts), len(self.vocab)), dtype=np.float32)
        norms = np.sqrt(matrix.multiply(matrix).sum(axis=1)).A1
        norms[norms == 0] = 1
        return csr_matrix(matrix.multiply(1 / norms[:, None]))

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dims), dtype=np.float32)
        vectors = np.asarray(self.tfidf(texts) @ self.components.T, dtype=np.float32)
        return _unit(vectors)

    def related_terms(self, query: str, limit: int = 6, exclude: set[str] | None = None) -> list[str]:
        """Vocabulary terms closest to the query in latent space (corpus-derived related concepts)."""
        vector = self.embed([query])[0]
        if not vector.any():
            return []
        term_vectors = _unit(self.components.T.copy())
        scores = term_vectors @ vector
        inverse = {index: term for term, index in self.vocab.items()}
        exclude = exclude or set()
        picked = []
        for index in np.argsort(-scores):
            term = inverse[int(index)]
            if term not in exclude and len(term) > 3 and not term.isdigit():
                picked.append(term)
            if len(picked) == limit:
                break
        return picked

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        terms = np.array(sorted(self.vocab, key=self.vocab.get))
        temporary = path.with_name(path.stem + ".tmp.npz")
        np.savez_compressed(temporary, terms=terms, idf=self.idf, components=self.components,
                            chunk_ids=self.chunk_ids, chunk_vectors=self.chunk_vectors)
        temporary.replace(path)

    @classmethod
    def load(cls, path: Path) -> "VectorModel":
        with np.load(path, allow_pickle=False) as data:
            vocab = {str(term): i for i, term in enumerate(data["terms"])}
            return cls(vocab, data["idf"], data["components"], data["chunk_ids"], data["chunk_vectors"])


def _unit(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return matrix / norms


def fit(chunk_ids: list[int], texts: list[str], dims: int = 160, max_vocab: int = 30000) -> VectorModel | None:
    n = len(texts)
    if n < 3:
        return None
    tokenized = [stems(text) for text in texts]
    df = Counter(term for tokens in tokenized for term in set(tokens))
    max_df = max(2, int(0.5 * n))
    min_df = 2 if n >= 20 else 1
    kept = [term for term, count in df.most_common() if min_df <= count <= max_df][:max_vocab]
    if len(kept) < 3:
        return None
    vocab = {term: i for i, term in enumerate(sorted(kept))}
    idf = np.array([np.log((1 + n) / (1 + df[term])) + 1 for term in sorted(kept)], dtype=np.float32)
    model = VectorModel(vocab, idf, np.zeros((0, len(vocab)), dtype=np.float32),
                        np.array(chunk_ids, dtype=np.int64), np.zeros((n, 0), dtype=np.float32))
    matrix = model.tfidf(texts)
    k = max(1, min(dims, min(matrix.shape) - 1))
    _, _, vt = svds(matrix.astype(np.float64), k=k, random_state=SEED)
    # svds returns singular vectors in arbitrary sign; fix the sign so saved models are reproducible.
    signs = np.sign(vt[np.arange(vt.shape[0]), np.abs(vt).argmax(axis=1)])
    model.components = (vt * signs[:, None]).astype(np.float32)
    model.chunk_vectors = _unit(np.asarray(matrix @ model.components.T, dtype=np.float32))
    return model


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b / denominator) if denominator else 0.0
