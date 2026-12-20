"""Evaluation metrics used by the experiment runner."""

from __future__ import annotations

import math

import numpy as np


def recall_at(ranked: list, relevant: dict, k: int) -> float:
    if not relevant:
        return 0.0
    return len({item for item in ranked[:k] if item in relevant}) / len(relevant)


def mrr(ranked: list, relevant: dict) -> float:
    for position, item in enumerate(ranked, 1):
        if item in relevant:
            return 1 / position
    return 0.0


def ndcg_at(ranked: list, relevant: dict, k: int) -> float:
    """Graded nDCG; `relevant` maps item -> gain (e.g. 2 primary, 1 partial)."""
    seen, dcg = set(), 0.0
    for position, item in enumerate(ranked[:k], 1):
        if item in relevant and item not in seen:
            dcg += (2 ** relevant[item] - 1) / math.log2(position + 1)
            seen.add(item)
    ideal = sorted(relevant.values(), reverse=True)[:k]
    idcg = sum((2 ** gain - 1) / math.log2(position + 1) for position, gain in enumerate(ideal, 1))
    return dcg / idcg if idcg else 0.0


def macro_f1(gold: list[str], predicted: list[str], labels: list[str]) -> dict:
    per_label = {}
    for label in labels:
        tp = sum(g == label and p == label for g, p in zip(gold, predicted))
        fp = sum(g != label and p == label for g, p in zip(gold, predicted))
        fn = sum(g == label and p != label for g, p in zip(gold, predicted))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_label[label] = {"precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
                            "support": sum(g == label for g in gold)}
    present = [label for label in labels if per_label[label]["support"]]
    accuracy = sum(g == p for g, p in zip(gold, predicted)) / len(gold) if gold else 0.0
    return {"macro_f1": round(sum(per_label[l]["f1"] for l in present) / len(present), 3) if present else 0.0,
            "accuracy": round(accuracy, 3), "per_label": per_label,
            "confusion": {g: {p: sum(a == g and b == p for a, b in zip(gold, predicted)) for p in labels} for g in labels}}


def silhouette(vectors: np.ndarray, labels: list[int]) -> float | None:
    """Mean silhouette with cosine distance; None when fewer than two clusters have members."""
    labels_arr = np.array(labels)
    clusters = sorted(set(labels))
    if len(clusters) < 2 or len(clusters) >= len(labels):
        return None
    unit = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
    distance = 1 - unit @ unit.T
    scores = []
    for i, label in enumerate(labels_arr):
        same = labels_arr == label
        if same.sum() <= 1:
            scores.append(0.0)
            continue
        a = distance[i, same].sum() / (same.sum() - 1)
        b = min(distance[i, labels_arr == other].mean() for other in clusters if other != label)
        scores.append((b - a) / max(a, b) if max(a, b) > 0 else 0.0)
    return round(float(np.mean(scores)), 4)


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3 or len(set(x)) < 2 or len(set(y)) < 2:
        return None
    rx = np.argsort(np.argsort(x)).astype(float)
    ry = np.argsort(np.argsort(y)).astype(float)
    return round(float(np.corrcoef(rx, ry)[0, 1]), 3)


def mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0
