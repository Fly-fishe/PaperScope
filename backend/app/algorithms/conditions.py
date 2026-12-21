"""Exploratory condition matching for scientific claims, with explicit unknown states."""
from __future__ import annotations

import re
import unicodedata

FIELDS = ("task", "dataset", "split", "window", "metric", "comparator")
OPTIONAL = ("protocol", "experimental_condition", "method")
ALIASES = {
    "mean reciprocal rank": "mrr",
    "normalized discounted cumulative gain": "ndcg",
    "normalised discounted cumulative gain": "ndcg",
    "exact match": "em",
    "zero shot": "zero-shot",
    "few shot": "few-shot",
    "in domain": "in-domain",
    "out of domain": "out-of-domain",
    "training/test": "train/test",
}
UNKNOWN = {"", "unknown", "未知", "n/a", "not reported", "unspecified"}


def normalize(value):
    if value is None:
        return ""
    clean = " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())
    clean = re.sub(r"\s*([/@])\s*", r"\1", clean)
    if clean in UNKNOWN:
        return ""
    return ALIASES.get(clean, clean)


def compare(left: dict, right: dict) -> dict:
    fields = FIELDS + tuple(name for name in OPTIONAL if name in left or name in right)
    rows = []
    for name in fields:
        a, b = normalize(left.get(name)), normalize(right.get(name))
        status = "unknown" if not a or not b else "same" if a == b else "different"
        rows.append({"field": name, "left": left.get(name), "right": right.get(name), "normalized_left": a,
                     "normalized_right": b, "status": status})
    different = any(r["status"] == "different" for r in rows)
    unknown = any(r["status"] == "unknown" for r in rows)
    applicability = "different" if different else "unknown" if unknown else "comparable"
    l, r = left.get("polarity"), right.get("polarity")
    relation = "unknown"
    if applicability == "comparable" and l in {"support", "refute"} and r in {"support", "refute"}:
        relation = "consistent" if l == r else "conflict"
    return {
        "conditions": rows,
        "applicability": applicability,
        "relation": relation,
        "exploratory": True,
        "method": "normalized explicit conditions; unknown does not establish comparability",
    }
