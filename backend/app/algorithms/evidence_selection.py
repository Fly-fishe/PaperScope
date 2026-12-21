"""Budgeted evidence coverage with inspectable heuristic demand estimates."""
import re
from .text import stems

CONDITIONS = {
    "zero-shot": ("zero-shot", "zero shot"),
    "few-shot": ("few-shot", "few shot"),
    "in-domain": ("in-domain", "in domain"),
    "out-of-domain": ("out-of-domain", "out of domain"),
    "long context": ("long context", "long contexts"),
    "recall": ("recall",),
    "ndcg": ("ndcg",),
    "mrr": ("mrr",),
    "accuracy": ("accuracy",),
}


def normalized(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def contains(text, phrase):
    return bool(re.search(r"(?<!\w)" + re.escape(normalized(phrase)) + r"(?!\w)", normalized(text)))


def requirements(question, plan):
    slots = [{"id": "question", "text": question, "kind": "topic", "weight": 1.0}]
    for entity in plan.get("entities", [])[:4]:
        slots.append({"id": "entity:" + entity.casefold(), "text": entity, "kind": "entity", "weight": 1.0})
    for name, aliases in CONDITIONS.items():
        if any(contains(question, a) for a in aliases):
            slots.append({"id": "condition:" + name, "text": name, "kind": "condition", "weight": 1.25})
    return slots


def relevance(row, slots):
    text = row["title"] + " " + row["text"]
    terms = set(stems(text))
    scores = {}
    for slot in slots:
        if slot["kind"] in {"entity", "condition"}:
            scores[slot["id"]] = float(contains(row["text"] if slot["kind"] == "condition" else text, slot["text"]))
        else:
            query = set(stems(slot["text"]))
            scores[slot["id"]] = len(query & terms) / max(1, len(query))
    return scores


def coverage(items, slots):
    return {slot["id"]: round(max((r["requirement_scores"].get(slot["id"], 0.) for r in items), default=0.), 4)
            for slot in slots}


def select(items, slots, k, token_budget, *, diverse=True):
    chosen = []
    remaining = list(items)
    current = coverage([], slots)
    used_tokens = 0
    while remaining and len(chosen) < k:
        feasible = [r for r in remaining if used_tokens + r["estimated_tokens"] <= token_budget]
        if not feasible:
            break

        def score(r):
            gain = sum(s["weight"] * max(0., r["requirement_scores"][s["id"]] - current[s["id"]]) for s in slots)
            novelty = 0.04 if r["document_id"] not in {c["document_id"] for c in chosen} else 0.
            return (0.7 * r["final_score"] + (0.3 * gain / sum(s["weight"] for s in slots) + novelty if diverse else 0.)) / max(1., r["estimated_tokens"] / 350) ** 0.25

        pick = max(feasible, key=lambda r: (score(r), -r["chunk_id"]))
        remaining.remove(pick)
        chosen.append(pick)
        used_tokens += pick["estimated_tokens"]
        current = coverage(chosen, slots)
    return chosen, current, used_tokens
