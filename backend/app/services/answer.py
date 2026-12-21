"""M3 evidence-grounded answers.

Engines:
* extractive (default, no model needed) - selects verbatim sentences from several documents with MMR
  and cites each one; abstains when no sentence clears the relevance threshold.
* llm      - an OpenAI-compatible model writes statements that must cite candidate evidence ids.
* paperqa  - PaperQA2 in its own environment; its contexts are mapped back to our candidates.

In every case the server keeps only citations whose ids belong to this request's candidate set and
re-verifies each cited excerpt against the stored source file.
"""

from __future__ import annotations

import math
import re
import sqlite3
import time
import uuid

import numpy as np

from .. import db
from ..algorithms import confidence
from ..algorithms.text import sentences, stem, stems, words
from ..config import settings
from ..paperqa_adapter import ModelUnavailable, llm, paperqa
from . import citations
from .ingest import vector_model
from .retrieval import Options, retrieve

ENGINES = ("extractive", "llm", "paperqa")
MAX_STATEMENTS = 4
CANDIDATE_CHUNKS = 10


def _new_id() -> str:
    return f"ev_{uuid.uuid4().hex[:12]}"


class Scorer:
    """Scores sentences against the question with IDF-weighted term coverage and latent similarity.

    Coverage weights each question term by its inverse document frequency in this project, so a
    term the collection never mentions ("ibuprofen") outweighs generic ones ("recommended").
    """

    def __init__(self, conn: sqlite3.Connection, project_id: int, strategy: str, question: str):
        self.model = vector_model(project_id, strategy)
        self.q_vec = self.model.embed([question])[0] if self.model else None
        total = conn.execute("SELECT COUNT(*) FROM chunks WHERE project_id = ? AND strategy = ?",
                             (project_id, strategy)).fetchone()[0]
        self.idf: dict[str, float] = {}
        for word in dict.fromkeys(words(question)):
            df = conn.execute("SELECT COUNT(*) FROM chunks_fts WHERE chunks_fts MATCH ? AND project_id = ? AND strategy = ?",
                              (f'"{word}"', project_id, strategy)).fetchone()[0]
            key = stem(word)
            self.idf[key] = max(self.idf.get(key, 0.0), math.log((total + 1) / (df + 1)) + 1)
        self.q_stems = set(self.idf)

    def lexical(self, text: str) -> tuple[float, int]:
        matched = self.q_stems & set(stems(text))
        total = sum(self.idf.values())
        return (sum(self.idf[t] for t in matched) / total if total else 0.0), len(matched)

    def dense(self, texts: list[str]) -> np.ndarray:
        if self.model is None or self.q_vec is None or not self.q_vec.any():
            return np.zeros(len(texts))
        return self.model.embed(texts) @ self.q_vec

    def similarity(self, a: str, b: str) -> float:
        if self.model is None:
            sa, sb = set(stems(a)), set(stems(b))
            return len(sa & sb) / max(1, len(sa | sb))
        va, vb = self.model.embed([a, b])
        return float(va @ vb)


BOILERPLATE = re.compile(r"proceedings of|association for computational linguistics|©|\bpages \d+|"
                         r"\b(?:university|institute|labs?)\b.*\b(?:university|institute|labs?|usa|china)\b|@|https?://|"
                         r"licen[cs]e|arxiv:\d", re.I)


def _junk(sentence: str) -> bool:
    tokens = sentence.split()
    if not 8 <= len(tokens) <= 90 or BOILERPLATE.search(sentence):
        return True
    numeric = sum(bool(re.fullmatch(r"[\d.,%±()\-–]+", t)) for t in tokens)
    return numeric / len(tokens) > 0.3 or sentence.count("et al.") >= 2


def sentence_candidates(chunks: list[dict], scorer: Scorer) -> list[dict]:
    found = []
    top = max((c["final_score"] for c in chunks), default=1.0) or 1.0
    for chunk in chunks:
        for start, end, sentence in sentences(chunk["text"]):
            if _junk(sentence):
                continue
            lex, matched = scorer.lexical(sentence)
            found.append({"chunk": chunk, "excerpt": sentence, "char_start": chunk["char_start"] + start,
                          "char_end": chunk["char_start"] + end, "lexical": lex, "matched": matched,
                          "chunk_score": chunk["final_score"] / top})
    dense = scorer.dense([c["excerpt"] for c in found]) if found else []
    for candidate, cos in zip(found, dense):
        candidate["cosine"] = float(cos)
        candidate["relevance"] = round(0.45 * candidate["lexical"] + 0.35 * max(0.0, float(cos))
                                       + 0.20 * candidate["chunk_score"], 4)
    found.sort(key=lambda c: -c["relevance"])
    return found


def supported(candidate: dict, n_terms: int) -> bool:
    lexical_ok = candidate["lexical"] >= 0.4 and candidate["matched"] >= min(2, n_terms)
    semantic_ok = candidate["cosine"] >= 0.45 and candidate["lexical"] >= 0.25
    return lexical_ok or semantic_ok


def select(candidates: list[dict], scorer: Scorer, limit: int = MAX_STATEMENTS) -> list[dict]:
    """Maximal marginal relevance with a bonus for documents not yet cited."""
    chosen: list[dict] = []
    pool = [c for c in candidates if supported(c, len(scorer.q_stems))]
    if not pool:
        return []
    best = pool[0]["relevance"]
    while pool and len(chosen) < limit:
        def mmr(c: dict) -> float:
            redundancy = max((len(set(stems(c["excerpt"])) & set(stems(s["excerpt"])))
                              / max(1, len(set(stems(c["excerpt"])))) for s in chosen), default=0.0)
            new_doc = 0.05 if all(s["chunk"]["document_id"] != c["chunk"]["document_id"] for s in chosen) else 0.0
            return c["relevance"] - 0.4 * redundancy + new_doc
        pick = max(pool, key=mmr)
        if pick["relevance"] < 0.6 * best or (chosen and mmr(pick) < 0.5 * best):
            break
        chosen.append(pick)
        pool.remove(pick)
    return chosen


def _evidence_record(candidate: dict, rank: int, documents: dict[int, dict], kind: str) -> dict:
    chunk = candidate["chunk"]
    document = documents[chunk["document_id"]]
    return {"id": _new_id(), "kind": kind, "document_id": chunk["document_id"], "document_sha256": document["sha256"],
            "document_title": document["title"], "year": document["year"], "authors": document["authors"],
            "venue": document["venue"], "url": document["url"], "file_type": document["file_type"],
            "location_unit": document["location_unit"], "chunk_id": chunk["chunk_id"], "page": chunk["page"],
            "section": chunk["section"], "char_start": candidate["char_start"], "char_end": candidate["char_end"],
            "excerpt": candidate["excerpt"], "rank": rank, "relevance": candidate.get("relevance", 0.0),
            "scores": {k: round(candidate.get(k, 0.0), 4) for k in ("relevance", "lexical", "cosine", "chunk_score")}
            | {k: chunk[k] for k in ("final_score", "sparse_score", "dense_score", "meta_score")}}


def answer(conn: sqlite3.Connection, project_id: int, question: str, engine: str = "extractive",
           document_ids: list[int] | None = None, fallback: bool = True, retrieval_override: dict | None = None) -> dict:
    if engine not in ENGINES:
        raise ValueError(f"Unknown engine {engine}")
    started = time.perf_counter()
    retrieval = retrieval_override or retrieve(conn, project_id, question, Options(k=CANDIDATE_CHUNKS, document_ids=document_ids))
    chunks = retrieval["results"]
    documents = {d["id"]: d for d in db.rows(conn, "SELECT * FROM documents WHERE project_id = ?", (project_id,))}
    scorer = Scorer(conn, project_id, retrieval["strategy"], retrieval.get("effective_query", question))
    candidates = sentence_candidates(chunks, scorer)
    config = {"engine": engine, "retrieval_method": retrieval["method"], "strategy": retrieval["strategy"],
              "alpha": retrieval["alpha"], "beta": retrieval["beta"], "candidate_chunks": CANDIDATE_CHUNKS,
              "max_statements": MAX_STATEMENTS, "thresholds": {"lexical": 0.4, "semantic_cosine": 0.45},
              "weights": confidence.WEIGHTS}
    if "evidence_trace" in retrieval:
        config["evidence_trace"] = retrieval["evidence_trace"]
        config["effective_query"] = retrieval.get("effective_query", question)
        config["wiki_revisions"] = [{"id": w["id"], "revision": w["revision"]} for w in retrieval["wiki_results"]]
    if engine == "llm":
        config["llm_model"] = settings.llm_model
    warnings: list[str] = []
    statements: list[dict] = []
    cited: list[dict] = []
    status = "answered"
    generator = engine

    candidate_records = [_evidence_record(_chunk_candidate(c), i + 1, documents, "candidate")
                         for i, c in enumerate(chunks)]
    try:
        if engine == "llm":
            statements, cited = _llm_statements(question, _balanced_llm_candidates(candidates), documents, warnings)
        elif engine == "paperqa":
            statements, cited = _paperqa_statements(question, candidates, documents, chunks, warnings)
    except ModelUnavailable as error:
        warnings.append(error.message)
        if not fallback:
            status = "model_unavailable"
        else:
            generator = "extractive_fallback"
    if status != "model_unavailable" and (engine == "extractive" or generator == "extractive_fallback"):
        picked = select(candidates, scorer)
        for marker, candidate in enumerate(picked, 1):
            record = _evidence_record(candidate, marker, documents, "citation")
            cited.append(record)
            statements.append({"text": candidate["excerpt"], "evidence_ids": [record["id"]], "markers": [marker]})
    if status != "model_unavailable" and not statements:
        status = "insufficient_evidence"

    for record in cited:
        check = citations.verify(documents.get(record["document_id"]), record)
        record["verified"] = check["verified"]
        record["verification"] = check
    by_id = {r["id"]: r for r in cited}
    for statement in statements:
        statement["verified"] = bool(statement["evidence_ids"]) and all(by_id[e]["verified"] for e in statement["evidence_ids"])
    used = [r for r in cited if any(r["id"] in s["evidence_ids"] for s in statements)]
    target = 1 if retrieval["plan"]["qtype"] == "factual" else 3
    conf = confidence.score(statements, used, documents, scorer.similarity, target) if status == "answered" else None
    text = " ".join(f"{s['text']} " + "".join(f"[{m}]" for m in s["markers"]) for s in statements)
    return {"status": status, "question": question, "answer": text.strip(), "generator": generator,
            "statements": statements, "citations": used, "candidates": candidate_records,
            "confidence": conf, "plan": retrieval["plan"], "warnings": warnings, "config": config,
            "elapsed_ms": round((time.perf_counter() - started) * 1000),
            "reason": None if statements else _abstain_reason(status, candidates, scorer)}


def _chunk_candidate(chunk: dict) -> dict:
    return {"chunk": chunk, "excerpt": chunk["text"], "char_start": chunk["char_start"], "char_end": chunk["char_end"],
            "relevance": chunk["final_score"]}


def _abstain_reason(status: str, candidates: list[dict], scorer: Scorer) -> str:
    if status == "model_unavailable":
        return "The selected model engine is unavailable."
    if not candidates:
        return "No passage in this project matched the question."
    best = candidates[0]
    return (f"The best sentence covered {best['lexical']:.0%} of the question terms with latent similarity "
            f"{best['cosine']:.2f}; the thresholds are 40% coverage, or 25% coverage with similarity 0.45.")


def _balanced_llm_candidates(candidates: list[dict], limit=14) -> list[dict]:
    """Give multiple retrieved evidence chunks a chance to contribute to generation."""
    chosen, seen = [], set()
    for candidate in candidates:
        cid = candidate["chunk"]["chunk_id"]
        if cid not in seen:
            chosen.append(candidate)
            seen.add(cid)
        if len(chosen) == limit:
            return chosen
    chosen_ids = {id(c) for c in chosen}
    return (chosen + [c for c in candidates if id(c) not in chosen_ids])[:limit]


def _llm_statements(question: str, candidates: list[dict], documents: dict, warnings: list[str]) -> tuple[list, list]:
    if not candidates:
        return [], []
    records = {f"E{i}": _evidence_record(c, i, documents, "citation") for i, c in enumerate(candidates, 1)}
    payload = [{"key": key, **record} for key, record in records.items()]
    response = llm.answer(question, payload)
    statements, cited, markers = [], [], {}
    if response.get("insufficient") is True:
        return [], []
    for item in response.get("statements", [])[:6]:
        ids = [i for i in item.get("evidence_ids", []) if i in records]
        dropped = [i for i in item.get("evidence_ids", []) if i not in records]
        if dropped:
            warnings.append(f"Discarded citation ids not in the candidate set: {', '.join(map(str, dropped))}")
        if not ids:
            warnings.append(f"Removed an uncited statement: {str(item.get('text', ''))[:80]}")
            continue
        for key in ids:
            if key not in markers:
                markers[key] = len(markers) + 1
                records[key]["rank"] = markers[key]
                cited.append(records[key])
        statements.append({"text": str(item.get("text", "")).strip(), "evidence_ids": [records[k]["id"] for k in ids],
                           "markers": [markers[k] for k in ids]})
    return statements, cited


def _paperqa_statements(question: str, candidates: list[dict], documents: dict, chunks: list[dict],
                        warnings: list[str]) -> tuple[list, list]:
    doc_ids = list(dict.fromkeys(c["document_id"] for c in chunks))[:5]
    files = [{"path": str(settings.upload_dir / documents[d]["storage_name"]), "document_id": d,
              "citation": f"{documents[d]['title']} ({documents[d]['year']})."} for d in doc_ids]
    result = paperqa.answer(question, files)
    statements, cited = [], []
    for _, _, sentence in sentences(" ".join(result.get("answer", "").split())):
        sentence_stems = set(stems(sentence))
        best, best_overlap = None, 0.0
        for context in result.get("contexts", []):
            for candidate in candidates:
                chunk = candidate["chunk"]
                if chunk["document_id"] != context.get("document_id"):
                    continue
                if context.get("pages") and not min(context["pages"]) <= chunk["page"] <= max(context["pages"]):
                    continue
                overlap = len(sentence_stems & set(stems(candidate["excerpt"]))) / max(1, len(sentence_stems))
                if overlap > best_overlap:
                    best, best_overlap = candidate, overlap
        if best is None or best_overlap < 0.3:
            warnings.append(f"PaperQA2 statement had no verifiable evidence: {sentence[:80]}")
            continue
        record = _evidence_record(best, len(cited) + 1, documents, "citation")
        cited.append(record)
        statements.append({"text": sentence, "evidence_ids": [record["id"]], "markers": [record["rank"]]})
    return statements, cited


def persist(conn: sqlite3.Connection, project_id: int, user_id: int, conversation_id: int | None, result: dict) -> dict:
    question = result["question"]
    if conversation_id is None:
        conversation_id = conn.execute("INSERT INTO conversations(project_id, user_id, title) VALUES (?, ?, ?)",
                                       (project_id, user_id, question[:80])).lastrowid
    conn.execute("UPDATE conversations SET updated_at = datetime('now') WHERE id = ?", (conversation_id,))
    conn.execute("INSERT INTO messages(conversation_id, project_id, role, content) VALUES (?, ?, 'user', ?)",
                 (conversation_id, project_id, question))
    message_id = conn.execute(
        "INSERT INTO messages(conversation_id, project_id, role, content, status, payload) VALUES (?, ?, 'assistant', ?, ?, ?)",
        (conversation_id, project_id, result["answer"], result["status"], db.dumps(result))).lastrowid
    for record in result["citations"] + result["candidates"]:
        conn.execute(
            """INSERT INTO evidence(id, project_id, message_id, document_id, document_sha256, document_title, chunk_id,
                   page, char_start, char_end, excerpt, rank, scores) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (record["id"], project_id, message_id, record["document_id"], record["document_sha256"],
             record["document_title"], record["chunk_id"], record["page"], record["char_start"], record["char_end"],
             record["excerpt"], record["rank"], db.dumps({**record["scores"], "kind": record["kind"]})))
    verified = {r["id"]: r.get("verified", False) for r in result["citations"]}
    for index, statement in enumerate(result["statements"]):
        for evidence_id, marker in zip(statement["evidence_ids"], statement["markers"]):
            conn.execute("INSERT INTO citations(message_id, statement_index, marker, evidence_id, verified) "
                         "VALUES (?, ?, ?, ?, ?)", (message_id, index, marker, evidence_id, int(verified[evidence_id])))
    return {"conversation_id": conversation_id, "message_id": message_id}
