"""Optional DeepSeek query normalization and evidence requirement extraction."""
from __future__ import annotations

import re

from ..config import settings
from ..paperqa_adapter import ModelUnavailable, llm


def prepare(question: str, mode: str):
    requested = mode == "llm" or (mode == "auto" and bool(re.search(r"[\u3400-\u9fff]", question)))
    if not requested or not settings.llm_configured:
        return question, [], {"mode": "rules", "model": None, "fallback": requested}
    prompt = (
        "Prepare a scientific literature retrieval query. Do not answer it or invent facts. "
        "Translate the question to English for English-language paper retrieval, preserving exact method and dataset names. "
        "Identify only explicit named entities and experimental conditions necessary for the question. "
        "Return JSON {query: string, requirements: [{kind: 'entity' or 'condition', text: string}]}. "
        "Use concise literal phrases likely to occur in scientific papers. Query: " + question
    )
    try:
        result = llm.chat_json(prompt, max_tokens=450)
        effective = result.get("query")
        if not isinstance(effective, str) or not effective.strip():
            raise ModelUnavailable("Query normalization returned no query.")
        slots = []
        for item in result.get("requirements", [])[:8]:
            if not isinstance(item, dict) or item.get("kind") not in {"entity", "condition"}:
                continue
            text = item.get("text")
            if isinstance(text, str) and 1 <= len(text.strip()) <= 100:
                slots.append({"id": item["kind"] + ":" + text.strip().casefold(), "text": text.strip(),
                              "kind": item["kind"], "weight": 1.25 if item["kind"] == "condition" else 1.})
        return effective.strip()[:500], slots, {"mode": "llm", "model": settings.llm_model, "fallback": False}
    except (ModelUnavailable, TypeError, ValueError):
        return question, [], {"mode": "rules", "model": settings.llm_model, "fallback": True}
