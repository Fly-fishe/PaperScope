"""Exploratory structured claim comparison, preserving unknown conditions."""

from __future__ import annotations

FIELDS = ("task", "dataset", "split", "window", "metric", "comparator")


def compare(left: dict, right: dict) -> dict:
    def clean(v):
        return " ".join(str(v or "").casefold().split())

    rows = []
    for name in FIELDS:
        a, b = clean(left.get(name)), clean(right.get(name))
        status = (
            "unknown"
            if a in {"", "unknown", "未知"} or b in {"", "unknown", "未知"}
            else "same" if a == b else "different"
        )
        rows.append({"field": name, "left": left.get(name), "right": right.get(name), "status": status})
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
        "method": "explicit condition matching; user-specified conditions",
    }
