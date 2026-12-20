"""Question understanding (M2): type classification, entity spotting, adaptive expansion and the
dynamic fusion weight alpha(q).

The rules are deliberately small and inspectable. Every decision is returned to the caller so the UI
and the experiment logs can show why a query was expanded or weighted the way it was.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re

from .text import STOP_WORDS, is_technical, raw_tokens, words

QUESTION_TYPES = ("factual", "comparative", "survey", "controversial")

COMPARATIVE = re.compile(r"\b(compare[ds]?|comparison|versus|vs\.?|differ(?:s|ence|ences)?|better than|worse than|"
                         r"outperform\w*|in contrast|relative to|between .+ and)\b", re.I)
SURVEY = re.compile(r"\b(overview|survey|summari[sz]e|landscape|trends?|approaches|methods for|ways to|"
                    r"what (?:are|kinds of)|review|state of the art|developments?)\b", re.I)
CONTROVERSIAL = re.compile(r"\b(debate[ds]?|controvers\w*|contradict\w*|disagree\w*|conflicting|really|"
                           r"is it true|does .+ (?:always|actually|really)|always|harm\w*|hurt\w*|evidence (?:for|against))\b", re.I)

# Small domain thesaurus; the latent model adds corpus-specific related terms on top of it.
SYNONYMS = {
    "retrieval": ["search", "retriever"], "retriever": ["retrieval", "encoder"], "search": ["retrieval"],
    "dense": ["embedding", "vector"], "embedding": ["dense", "representation"], "sparse": ["lexical", "bm25"],
    "lexical": ["sparse", "bm25"], "bm25": ["lexical", "sparse"], "passage": ["document", "context"],
    "document": ["passage"], "question": ["query"], "query": ["question"], "llm": ["language", "model"],
    "generation": ["generate", "decoding"], "augmented": ["augmentation", "retrieval"],
    "long": ["lengthy"], "context": ["input", "passage"], "compression": ["quantization", "footprint"],
    "pretraining": ["pre-training", "pretrain"], "pre-training": ["pretraining"], "negative": ["negatives", "hard"],
    "zero-shot": ["unsupervised", "transfer"], "unsupervised": ["zero-shot"], "accuracy": ["performance"],
    "granularity": ["unit", "proposition"], "hallucination": ["factual", "faithful"],
}
SUPPORT_CUES = ["improves", "outperforms", "effective", "gains"]
OPPOSE_CUES = ["fails", "worse", "degrades", "limitation"]


@dataclass
class QueryPlan:
    question: str
    qtype: str
    entities: list[str]
    keywords: list[str]
    technical_density: float
    content_length: int
    subqueries: list[dict] = field(default_factory=list)  # {"text", "weight", "purpose"}
    alpha: float = 0.5
    beta: float = 0.1
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def classify(question: str) -> str:
    if CONTROVERSIAL.search(question):
        return "controversial"
    if COMPARATIVE.search(question):
        return "comparative"
    if SURVEY.search(question):
        return "survey"
    return "factual"


def entities(question: str) -> list[str]:
    found = []
    for token in raw_tokens(question):
        clean = token.strip(".")
        if clean.lower() in STOP_WORDS or len(clean) < 2:
            continue
        if is_technical(clean) or (clean[0].isupper() and clean.lower() not in {"how", "what", "which", "why", "does", "do", "is", "are", "can"}
                                   and question.find(clean) > 0):
            if clean not in found:
                found.append(clean)
    return found


DEFAULT_ALPHA = {"factual": 0.35, "comparative": 0.45, "survey": 0.65, "controversial": 0.5}


def plan(question: str, related: list[str] | None = None, adaptive: bool = True,
         base_alpha: dict[str, float] | None = None, beta: float = 0.1) -> QueryPlan:
    qtype = classify(question)
    ents = entities(question)
    keywords = list(dict.fromkeys(words(question)))
    tokens = [t for t in raw_tokens(question) if t.lower() not in STOP_WORDS]
    density = round(sum(is_technical(t) for t in tokens) / max(1, len(tokens)), 3)
    result = QueryPlan(question, qtype, ents, keywords, density, len(keywords), beta=beta)
    result.subqueries.append({"text": question, "weight": 1.0, "purpose": "original"})
    if not adaptive:
        return result

    if qtype == "factual":
        result.reasons.append("factual: keep exact keywords, no broad expansion")
    elif qtype == "comparative":
        targets = ents if len(ents) >= 2 else []
        shared = [k for k in keywords if k not in {e.lower() for e in ents}]
        for entity in targets[:4]:
            result.subqueries.append({"text": " ".join([entity] + shared[:6]), "weight": 0.8,
                                      "purpose": f"comparison target {entity}"})
        result.reasons.append(f"comparative: one sub-query per object ({', '.join(targets[:4]) or 'none found'})")
    elif qtype == "survey":
        synonyms = [s for k in keywords for s in SYNONYMS.get(k, []) if s not in keywords]
        extra = list(dict.fromkeys(synonyms + (related or [])))[:8]
        if extra:
            result.subqueries.append({"text": " ".join(keywords + extra), "weight": 0.6,
                                      "purpose": "synonyms and related concepts"})
        result.reasons.append(f"survey: added synonyms/related terms {extra}")
    else:
        core = " ".join(keywords[:8])
        result.subqueries.append({"text": f"{core} {' '.join(SUPPORT_CUES)}", "weight": 0.6, "purpose": "supporting evidence"})
        result.subqueries.append({"text": f"{core} {' '.join(OPPOSE_CUES)}", "weight": 0.6, "purpose": "opposing evidence"})
        result.reasons.append("controversial: paired supporting and opposing queries")

    alpha = (base_alpha or DEFAULT_ALPHA)[qtype]
    result.reasons.append(f"base alpha for {qtype} = {alpha}")
    if density >= 0.2:
        shift = round(min(0.3, 0.6 * density), 3)
        alpha -= shift
        result.reasons.append(f"technical-term density {density} -> alpha -{shift} (favour sparse)")
    if len(keywords) >= 10:
        alpha += 0.05
        result.reasons.append("long natural-language question -> alpha +0.05 (favour dense)")
    if len(ents) >= 3:
        alpha -= 0.05
        result.reasons.append(f"{len(ents)} named entities -> alpha -0.05")
    result.alpha = round(min(0.85, max(0.15, alpha)), 3)
    return result
