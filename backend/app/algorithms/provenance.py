"""Stable source identity for retrieval evidence, independent of Wiki representation."""
from hashlib import sha256


def identity(chunk: dict, document_hash: str) -> str:
    text_hash = sha256(chunk["text"].encode("utf-8")).hexdigest()
    return f'{chunk["document_id"]}:{document_hash}:{chunk["page"]}:{chunk["char_start"]}:{chunk["char_end"]}:{text_hash}'


def unique_evidence(candidates: list[dict]) -> list[dict]:
    # Exact identity only. Overlapping passages may describe different experiments.
    best = {}
    for candidate in candidates:
        key = candidate["evidence_id"]
        if key not in best or candidate["final_score"] > best[key]["final_score"]:
            best[key] = candidate
    return list(best.values())
