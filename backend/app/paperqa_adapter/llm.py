"""OpenAI-compatible chat adapter that must answer with evidence ids from the candidate set."""

from __future__ import annotations

import json
import re

import httpx

from ..config import settings
from . import ModelUnavailable

ANSWER_PROMPT = """You answer questions about scientific papers using ONLY the numbered evidence below.
Return JSON: {{"statements": [{{"text": "...", "evidence_ids": ["E1"]}}], "insufficient": false}}.
Every statement must cite at least one evidence id that directly supports it. Use at most 5 statements.
If the evidence does not answer the question, return {{"statements": [], "insufficient": true}}.

Question: {question}

Evidence:
{evidence}"""

STANCE_PROMPT = """Classify how the evidence relates to the claim. Labels: support, partial_support, neutral,
conditional_refute, refute. Return JSON {{"label": "...", "reason": "one sentence"}}.

Claim: {claim}
Evidence ({title}): {evidence}"""


def chat_json(prompt: str, max_tokens: int = 800) -> dict:
    if not settings.llm_configured:
        raise ModelUnavailable("No language model is configured (set LLM_BASE_URL and LLM_MODEL).")
    headers = {"Authorization": f"Bearer {settings.llm_api_key}"} if settings.llm_api_key else {}
    body = {"model": settings.llm_model, "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}]}
    try:
        response = httpx.post(f"{settings.llm_base_url}/chat/completions", json=body, headers=headers,
                              timeout=settings.llm_timeout)
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
    except httpx.TimeoutException as error:
        raise ModelUnavailable(f"The language model did not answer within {settings.llm_timeout:.0f} s.") from error
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as error:
        raise ModelUnavailable(f"The language model request failed ({type(error).__name__}).") from error
    match = re.search(r"\{.*\}", content, re.S)
    if not match:
        raise ModelUnavailable("The language model did not return JSON.")
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as error:
        raise ModelUnavailable("The language model returned malformed JSON.") from error


def answer(question: str, evidence: list[dict]) -> dict:
    listing = "\n".join(f"[{e['key']}] ({e['document_title']}, p.{e['page']}) {e['excerpt']}" for e in evidence)
    return chat_json(ANSWER_PROMPT.format(question=question, evidence=listing))


def stance(claim: str, title: str, evidence: str) -> dict:
    return chat_json(STANCE_PROMPT.format(claim=claim, title=title, evidence=evidence), max_tokens=200)
