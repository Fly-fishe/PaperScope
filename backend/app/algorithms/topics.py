"""M5 topic clustering and trend scoring.

Baseline: average-linkage clustering on semantic similarity alone. Improvement: the similarity used for
linking is blended with a time affinity, sim' = (1 - lambda) * sim + lambda * exp(-|y_i - y_j| / tau), so
that papers from distant years are less likely to be merged into one undifferentiated topic. Keywords
come from class-based TF-IDF so that topics that share frequent words are separated by their
distinctive terms. Trends use yearly topic shares, not raw counts.
"""

from __future__ import annotations

from collections import Counter
import math

import numpy as np

from .metrics import silhouette
from .text import stem, stems, words

GENERIC = set(words("model models method methods result results approach task tasks data dataset datasets "
                    "show shown table figure section work propose proposed et al performance language large "
                    "based set number train training test evaluation evaluate first two one new different "
                    "however example examples use given high best also used"))


def similarity_matrix(vectors: np.ndarray, years: list[int | None], time_weight: float, tau: float) -> np.ndarray:
    unit = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
    semantic = np.clip(unit @ unit.T, -1, 1)
    if time_weight <= 0:
        return semantic
    known = [y for y in years if y]
    fill = float(np.median(known)) if known else 0.0
    y = np.array([float(v) if v else fill for v in years])
    affinity = np.exp(-np.abs(y[:, None] - y[None, :]) / tau)
    return (1 - time_weight) * semantic + time_weight * affinity


def agglomerative(similarity: np.ndarray, k: int) -> list[int]:
    """Average-linkage agglomerative clustering down to `k` clusters (deterministic)."""
    clusters = {i: [i] for i in range(len(similarity))}
    while len(clusters) > k:
        keys = sorted(clusters)
        best, pair = -math.inf, None
        for a_index, a in enumerate(keys):
            for b in keys[a_index + 1:]:
                value = similarity[np.ix_(clusters[a], clusters[b])].mean()
                if value > best:
                    best, pair = value, (a, b)
        a, b = pair
        clusters[a].extend(clusters.pop(b))
    labels = [0] * len(similarity)
    for label, key in enumerate(sorted(clusters, key=lambda key: min(clusters[key]))):
        for member in clusters[key]:
            labels[member] = label
    return labels


def keywords(texts_by_cluster: dict[int, str], limit: int = 6) -> dict[int, list[str]]:
    """Class-based TF-IDF over concatenated cluster texts; returns readable surface words."""
    counts = {c: Counter(t for t in stems(text) if t not in GENERIC and len(t) > 2 and not t.isdigit())
              for c, text in texts_by_cluster.items()}
    surface: dict[str, Counter] = {}
    for text in texts_by_cluster.values():
        for word in words(text):
            surface.setdefault(stem(word), Counter())[word] += 1
    average = sum(sum(c.values()) for c in counts.values()) / max(1, len(counts))
    total = Counter()
    for c in counts.values():
        total.update(c)
    result = {}
    for cluster, c in counts.items():
        size = sum(c.values()) or 1
        scored = {t: (n / size) * math.log(1 + average / total[t]) for t, n in c.items() if n >= 2}
        top = sorted(scored, key=scored.get, reverse=True)[:limit]
        result[cluster] = [surface[t].most_common(1)[0][0] if t in surface else t for t in top]
    return result


def coherence(top_words: list[str], document_terms: list[set[str]]) -> float | None:
    """Mean normalised PMI of keyword pairs over document co-occurrence."""
    n = len(document_terms)
    if n < 2 or len(top_words) < 2:
        return None
    values = []
    for i, a in enumerate(top_words):
        for b in top_words[i + 1:]:
            pa = sum(a in d for d in document_terms) / n
            pb = sum(b in d for d in document_terms) / n
            pab = sum(a in d and b in d for d in document_terms) / n
            if pab == 0:
                values.append(-1.0)
            elif pab == 1:
                values.append(1.0)
            else:
                values.append(math.log(pab / (pa * pb)) / -math.log(pab))
    return round(sum(values) / len(values), 4)


def choose_k(vectors: np.ndarray, similarity: np.ndarray, k_min: int = 2, k_max: int = 6) -> tuple[int, list[int], list[dict]]:
    n = len(vectors)
    tried = []
    best = None
    for k in range(k_min, min(k_max, n - 1) + 1):
        labels = agglomerative(similarity, k)
        sil = silhouette(vectors, labels)
        tried.append({"k": k, "silhouette": sil})
        if sil is not None and (best is None or sil > best[0]):
            best = (sil, k, labels)
    if best is None:
        return 1, [0] * n, tried
    return best[1], best[2], tried


def trend(by_year: dict[int, int], corpus_by_year: dict[int, int], min_papers: int = 3, min_years: int = 2,
          threshold: float = 0.08, half_life: float = 2.0) -> dict:
    """Recency-weighted slope of yearly topic share -> emerging / stable / declining / insufficient."""
    years = sorted(corpus_by_year)
    papers = sum(by_year.values())
    covered = [y for y in years if by_year.get(y)]
    shares = {y: by_year.get(y, 0) / corpus_by_year[y] for y in years}
    config = {"min_papers": min_papers, "min_years": min_years, "threshold": threshold, "half_life_years": half_life,
              "window": [years[0], years[-1]] if years else []}
    if papers < min_papers or len(covered) < min_years or len(years) < 3:
        return {"status": "insufficient", "slope": None, "shares": shares, "config": config,
                "reason": f"{papers} paper(s) over {len(covered)} year(s)"}
    x = np.array(years, dtype=float)
    y = np.array([shares[v] for v in years])
    weights = np.array([0.5 ** ((years[-1] - v) / half_life) * min(1.0, corpus_by_year[v] / 2) for v in years])
    x_mean = np.average(x, weights=weights)
    y_mean = np.average(y, weights=weights)
    slope = float(np.sum(weights * (x - x_mean) * (y - y_mean)) / max(1e-9, np.sum(weights * (x - x_mean) ** 2)))
    status = "emerging" if slope > threshold else "declining" if slope < -threshold else "stable"
    return {"status": status, "slope": round(slope, 4), "shares": {k: round(v, 3) for k, v in shares.items()},
            "config": config, "reason": f"weighted share slope {slope:+.3f} per year"}
