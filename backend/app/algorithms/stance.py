"""M4 stance classification and evidence-weighted conflict grading.

Each paper's best evidence is labelled against the claim as one of: support, partial_support, neutral,
conditional_refute, refute, or insufficient (no relevant evidence). The rule-based classifier uses
relevance, polarity cues, hedges and condition markers; an LLM classifier can replace it through the
model adapter. Conflict grading weighs both sides by relevance x source quality x cue strength.
"""

from __future__ import annotations

import re

from .text import stems

LABELS = ["support", "partial_support", "neutral", "conditional_refute", "refute", "insufficient"]
LABEL_ZH = {"support": "支持", "partial_support": "部分支持", "neutral": "中立", "conditional_refute": "条件性反驳",
            "refute": "明确反驳", "insufficient": "证据不足"}
LEVELS = ["none", "mild", "moderate", "high", "insufficient"]
LEVEL_ZH = {"none": "无明显争议", "mild": "轻度争议", "moderate": "中度争议", "high": "高度争议", "insufficient": "证据不足"}

POSITIVE = re.compile(r"\b(outperform\w*|improv\w*|better|superior|surpass\w*|effective(?:ly)?|benefit\w*|"
                      r"gains?|boost\w*|state-of-the-art|significant(?:ly)?|achiev\w*|help\w*|enabl\w*|robust)\b", re.I)
NEGATIVE = re.compile(r"\b(fail\w*|worse|underperform\w*|degrad\w*|hurt\w*|harm\w*|struggl\w*|decreas\w*|"
                      r"drop\w*|lag\w*|inferior|ineffective|unable|cannot|can't|does not|do not|did not|no improvement|"
                      r"not (?:improve|help|always|robust|reliable)|limitation\w*|lost|suffer\w*|poor\w*|"
                      r"diminish\w*|saturat\w*|unnecessary)\b", re.I)
CONDITION = re.compile(r"\b(only (?:when|if|for|on)|when|unless|if|under|depend\w*|for (?:less|more) popular|"
                       r"long-tail|low-resource|in some|certain|particular(?:ly)?|whereas|while|however|but|"
                       r"except|although|zero-shot|out-of-domain)\b", re.I)
HEDGE = re.compile(r"\b(may|might|can|could|partially|somewhat|slight(?:ly)?|modest\w*|marginal\w*|comparable|"
                   r"competitive|similar|some)\b", re.I)
COMPARISON = re.compile(r"\b(outperform\w*|better than|superior to|surpass\w*|beats?)\b", re.I)
NEGATED_CLAIM = re.compile(r"\b(not|no|never|fail\w*|worse|hurt\w*|degrad\w*)\b", re.I)


def reversed_comparison(claim: str, evidence: str) -> bool:
    """True when the evidence states the claim's comparison the other way round ("Y outperforms X")."""
    claim_match, evidence_match = COMPARISON.search(claim), COMPARISON.search(evidence)
    if not claim_match or not evidence_match:
        return False
    subject = set(stems(claim[:claim_match.start()]))
    obj = set(stems(claim[claim_match.end():]))
    before = set(stems(evidence[:evidence_match.start()]))
    after = set(stems(evidence[evidence_match.end():]))
    distinct_subject, distinct_object = subject - obj, obj - subject
    return bool(distinct_object & before and distinct_subject & after
                and not (distinct_subject & before and distinct_object & after))


def classify(claim: str, evidence: str, relevance: float, min_relevance: float = 0.3) -> dict:
    if relevance < min_relevance:
        return {"label": "insufficient", "strength": 0.0, "cues": [], "reason": f"relevance {relevance:.2f} < {min_relevance}"}
    positive = POSITIVE.findall(evidence)
    negative = NEGATIVE.findall(evidence)
    conditions = CONDITION.findall(evidence)
    hedges = HEDGE.findall(evidence)
    # If the claim itself is negative ("X does not help"), positive evidence argues against it.
    flipped = bool(NEGATED_CLAIM.search(claim)) != reversed_comparison(claim, evidence)
    if flipped:
        positive, negative = negative, positive
    cues = [f"+{c}" for c in positive] + [f"-{c}" for c in negative] + [f"?{c}" for c in conditions + hedges]
    polarity = len(positive) - len(negative)
    strength = min(1.0, 0.4 + 0.15 * (len(positive) + len(negative)))
    if negative and polarity <= 0:
        label = "conditional_refute" if conditions or (positive and polarity == 0) else "refute"
    elif positive:
        label = "partial_support" if hedges or conditions or negative else "support"
    else:
        label, strength = "neutral", 0.3
    if relevance < min_relevance + 0.1 and label in {"support", "refute"}:
        label = "partial_support" if label == "support" else "conditional_refute"
    return {"label": label, "strength": round(strength, 3), "cues": cues[:12],
            "reason": ("comparison stated in reverse; " if reversed_comparison(claim, evidence) else "")
                      + f"{len(positive)} supporting cue(s), {len(negative)} opposing cue(s), "
                      f"{len(conditions)} condition(s), {len(hedges)} hedge(s)"}


def cue_count(text: str) -> int:
    """Number of evaluative cues; claim sentences usually state a direction."""
    return len(POSITIVE.findall(text)) + len(NEGATIVE.findall(text))


WEIGHT = {"support": 1.0, "partial_support": 0.5, "conditional_refute": 0.5, "refute": 1.0}


def grade(stances: list[dict], min_papers: int = 2) -> dict:
    """`stances`: [{"label", "strength", "relevance", "quality"}] -> conflict level with its basis."""
    informative = [s for s in stances if s["label"] not in {"insufficient"}]
    support = sum(WEIGHT[s["label"]] * s["strength"] * s["relevance"] * s["quality"]
                  for s in informative if s["label"] in {"support", "partial_support"})
    oppose = sum(WEIGHT[s["label"]] * s["strength"] * s["relevance"] * s["quality"]
                 for s in informative if s["label"] in {"refute", "conditional_refute"})
    basis = {"papers": len(stances), "informative_papers": len(informative), "support_weight": round(support, 3),
             "oppose_weight": round(oppose, 3)}
    if len(informative) < min_papers or support + oppose < 0.15:
        level = "insufficient"
        basis["rule"] = f"fewer than {min_papers} papers with relevant evidence or total evidence weight < 0.15"
    else:
        ratio = min(support, oppose) / max(support, oppose) if max(support, oppose) else 0.0
        has_explicit = any(s["label"] == "refute" for s in informative) and any(s["label"] == "support" for s in informative)
        basis["balance_ratio"] = round(ratio, 3)
        if ratio < 0.15:
            level = "none"
        elif ratio < 0.4:
            level = "mild"
        elif ratio < 0.7 and not has_explicit:
            level = "moderate"
        else:
            level = "high"
        basis["rule"] = ("balance = min(support, oppose) / max(support, oppose); <0.15 none, <0.4 mild, "
                         "<0.7 moderate, otherwise high; explicit support and refutation together raise moderate to high")
    return {"level": level, "label": LEVEL_ZH[level], "basis": basis}
