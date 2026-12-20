"""M3 answer confidence from multiple evidence items.

Confidence = w1*Relevance + w2*Agreement + w3*SourceDiversity + w4*SourceQuality + w5*CitationCoverage

The score summarises the evidence behind an answer. It is not a calibrated probability that the
answer is correct, and the UI shows every component next to the total.
"""

from __future__ import annotations

from itertools import combinations
import re

WEIGHTS = {"relevance": 0.30, "agreement": 0.15, "diversity": 0.15, "quality": 0.10, "coverage": 0.30}
CONTRAST = re.compile(r"\b(however|but|not|no|fails?|worse|degrade\w*|hurts?|unlike|whereas|limited)\b", re.I)
PEER_REVIEWED = re.compile(r"\b(acl|emnlp|naacl|eacl|coling|tacl|neurips|nips|icml|iclr|sigir|kdd|aaai|ijcai|cvpr|"
                           r"iccv|eccv|www|cikm|wsdm|journal|transactions|nature|science)\b", re.I)


def source_quality(document: dict) -> float:
    score = 0.2
    if document.get("year"):
        score += 0.2
    if document.get("venue") and PEER_REVIEWED.search(document["venue"]):
        score += 0.3
    elif document.get("venue"):
        score += 0.15
    if document.get("doi") or document.get("url"):
        score += 0.15
    if document.get("metadata_source") in {"manifest", "crossref"}:
        score += 0.15
    return round(min(1.0, score), 3)


def agreement(cited: list[dict], similarity) -> tuple[float | None, str]:
    """Mean latent similarity between statements from different documents, minus a contrast penalty."""
    pairs = [(a, b) for a, b in combinations(cited, 2) if a["document_id"] != b["document_id"]]
    if not pairs:
        return None, "single source: agreement cannot be measured"
    values = []
    for a, b in pairs:
        value = max(0.0, similarity(a["excerpt"], b["excerpt"]))
        if bool(CONTRAST.search(a["excerpt"])) != bool(CONTRAST.search(b["excerpt"])):
            value -= 0.2
        values.append(max(0.0, min(1.0, value)))
    return round(sum(values) / len(values), 3), f"{len(pairs)} cross-document pair(s)"


def score(statements: list[dict], cited: list[dict], documents: dict[int, dict], similarity, target_sources: int = 3) -> dict:
    """`statements`: [{"evidence_ids": [...], "verified": bool}], `cited`: evidence dicts with `relevance`.

    `target_sources` is how many independent papers the question type calls for: one for a factual
    question about a single method, three for comparative, survey and controversial questions.
    """
    if not statements or not cited:
        return {"total": 0.0, "level": "low", "components": {}, "weights": WEIGHTS,
                "notes": ["no cited evidence"], "calibrated": False}
    relevance = round(sum(c["relevance"] for c in cited) / len(cited), 3)
    agree, agree_note = agreement(cited, similarity)
    distinct = {c["document_id"] for c in cited}
    diversity = round(min(1.0, len(distinct) / target_sources), 3)
    quality = round(sum(source_quality(documents[d]) for d in distinct) / len(distinct), 3)
    coverage = round(sum(bool(s["evidence_ids"]) and s["verified"] for s in statements) / len(statements), 3)
    components = {"relevance": relevance, "agreement": agree if agree is not None else 0.5,
                  "diversity": diversity, "quality": quality, "coverage": coverage}
    total = round(sum(WEIGHTS[k] * v for k, v in components.items()), 3)
    level = "high" if total >= 0.7 else "medium" if total >= 0.5 else "low"
    notes = [agree_note, f"{len(distinct)} independent source(s), target {target_sources}"]
    if agree is None:
        notes.append("agreement set to the neutral value 0.5")
    return {"total": total, "level": level, "components": components, "weights": WEIGHTS, "notes": notes,
            "calibrated": False}
