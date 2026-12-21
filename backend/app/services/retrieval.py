"""M2 retrieval: BM25 over SQLite FTS5, latent-vector search and score fusion.

FinalScore = alpha(q) * Dense + (1 - alpha(q)) * Sparse + beta * Metadata

Sparse and dense scores are rank-normalised (top hit = 1) so that the two lists are comparable;
`method` selects the baselines used in experiments:

* bm25    - sparse only, original question only (the prototype baseline)
* dense   - latent vectors only
* fixed   - alpha = 0.5, beta = 0.1, no query expansion
* dynamic - adaptive expansion and alpha(q) from the query plan
"""

from __future__ import annotations

from dataclasses import dataclass
import sqlite3
import time

import numpy as np

from ..algorithms import query as query_rules
from ..algorithms.text import terms, words
from .ingest import vector_model

METHODS = ("bm25", "dense", "fixed", "dynamic", "semantic")
RRF_K = 10
POOL = 150
SECTION_PRIOR = {"abstract": 1.0, "introduction": 0.8, "conclusion": 0.8, "method": 0.65, "results": 0.65,
                 "body": 0.55, "related": 0.4, "limitations": 0.6, "appendix": 0.3, "references": 0.0}


@dataclass
class Options:
    method: str = "dynamic"
    k: int = 10
    strategy: str | None = None
    document_ids: list[int] | None = None
    exclude_references: bool = True
    dedupe_pages: bool = True
    base_alpha: dict | None = None
    beta: float = 0.1
    expand: bool = True


def _rank_score(rank: int) -> float:
    return (RRF_K + 1) / (RRF_K + rank)


def _fts_query(text: str) -> str:
    keywords = sorted(set(words(text)))
    return " OR ".join(f'"{word}"' for word in keywords)


def _filters(options: Options) -> tuple[str, list]:
    clauses, params = [], []
    if options.document_ids == []:
        clauses.append("0")
    elif options.document_ids:
        clauses.append(f"c.document_id IN ({','.join('?' * len(options.document_ids))})")
        params.extend(options.document_ids)
    if options.exclude_references:
        clauses.append("c.section != 'references'")
    return (" AND " + " AND ".join(clauses)) if clauses else "", params


def sparse_search(conn: sqlite3.Connection, project_id: int, strategy: str, subqueries: list[dict],
                  options: Options) -> dict[int, dict]:
    extra, params = _filters(options)
    scores: dict[int, dict] = {}
    for sub in subqueries:
        match = _fts_query(sub["text"])
        if not match:
            continue
        found = conn.execute(
            f"""SELECT c.id, -bm25(chunks_fts) AS bm25 FROM chunks_fts f JOIN chunks c ON c.id = f.chunk_id
                JOIN documents d ON d.id = c.document_id
                WHERE chunks_fts MATCH ? AND f.project_id = ? AND f.strategy = ? AND d.deleted_at IS NULL AND d.status = 'indexed' {extra}
                ORDER BY bm25 DESC LIMIT {POOL}""",
            (match, project_id, strategy, *params)).fetchall()
        for rank, (chunk_id, bm25) in enumerate(found, 1):
            entry = scores.setdefault(chunk_id, {"score": 0.0, "bm25": 0.0, "rank": rank})
            entry["score"] = max(entry["score"], sub["weight"] * _rank_score(rank))
            entry["bm25"] = max(entry["bm25"], bm25)
            entry["rank"] = min(entry["rank"], rank)
    return scores


def dense_search(conn: sqlite3.Connection, project_id: int, strategy: str, subqueries: list[dict],
                 options: Options) -> dict[int, dict]:
    model = vector_model(project_id, strategy)
    if model is None:
        return {}
    extra, params = _filters(options)
    allowed = {r[0] for r in conn.execute(
        f"SELECT c.id FROM chunks c JOIN documents d ON d.id = c.document_id WHERE c.project_id = ? "
        f"AND c.strategy = ? AND d.deleted_at IS NULL AND d.status = 'indexed' {extra}", (project_id, strategy, *params))}
    mask = np.isin(model.chunk_ids, list(allowed))
    if not mask.any():
        return {}
    ids = model.chunk_ids[mask]
    matrix = model.chunk_vectors[mask]
    scores: dict[int, dict] = {}
    for sub in subqueries:
        vector = model.embed([sub["text"]])[0]
        if not vector.any():
            continue
        similarity = matrix @ vector
        order = np.argsort(-similarity)[:POOL]
        for rank, index in enumerate(order, 1):
            chunk_id = int(ids[index])
            entry = scores.setdefault(chunk_id, {"score": 0.0, "cosine": 0.0, "rank": rank})
            entry["score"] = max(entry["score"], sub["weight"] * _rank_score(rank))
            entry["cosine"] = max(entry["cosine"], float(similarity[index]))
            entry["rank"] = min(entry["rank"], rank)
    return scores


def metadata_score(question_terms: set[str], title: str, section: str) -> float:
    title_terms = terms(title)
    overlap = len(question_terms & title_terms) / max(1, min(len(question_terms), len(title_terms)))
    return round(0.5 * min(1.0, overlap) + 0.5 * SECTION_PRIOR.get(section, 0.5), 4)


def project_strategy(conn: sqlite3.Connection, project_id: int) -> str:
    found = conn.execute("SELECT chunk_strategy FROM projects WHERE id = ?", (project_id,)).fetchone()
    return found[0] if found else "structural"


def retrieve(conn: sqlite3.Connection, project_id: int, question: str, options: Options | None = None) -> dict:
    options = options or Options()
    if options.method == "semantic":
        from .semantic_retrieval import retrieve as semantic_retrieve
        return semantic_retrieve(conn, project_id, question, options)
    if options.method not in METHODS:
        raise ValueError(f"Unknown retrieval method {options.method}")
    started = time.perf_counter()
    strategy = options.strategy or project_strategy(conn, project_id)
    model = vector_model(project_id, strategy)
    adaptive = options.method == "dynamic"
    related = []
    if adaptive and model is not None and query_rules.classify(question) == "survey":
        related = model.related_terms(question, exclude=set(words(question)))
    plan = query_rules.plan(question, related=related, adaptive=adaptive, base_alpha=options.base_alpha,
                            beta=options.beta)
    if not options.expand:
        plan.subqueries = plan.subqueries[:1]
        plan.reasons.append("query expansion disabled")
    if options.method == "bm25":
        alpha, beta = 0.0, 0.0
    elif options.method == "dense":
        alpha, beta = 1.0, 0.0
    elif options.method == "fixed":
        alpha, beta = 0.5, options.beta
    else:
        alpha, beta = plan.alpha, plan.beta

    sparse = sparse_search(conn, project_id, strategy, plan.subqueries, options) if alpha < 1 else {}
    dense = dense_search(conn, project_id, strategy, plan.subqueries, options) if alpha > 0 else {}
    candidate_ids = list(set(sparse) | set(dense))
    if not candidate_ids:
        return {"plan": plan.to_dict(), "method": options.method, "strategy": strategy, "alpha": alpha, "beta": beta,
                "results": [], "pool_size": 0, "duplicate_ratio": 0.0,
                "elapsed_ms": round((time.perf_counter() - started) * 1000)}
    info = {}
    for i in range(0, len(candidate_ids), 900):
        batch = candidate_ids[i:i + 900]
        for found in conn.execute(
                f"""SELECT c.id, c.document_id, c.page, c.chunk_no, c.section, c.heading, c.char_start, c.char_end,
                           c.text, d.title, d.year, d.authors, d.venue, d.url, d.file_type, d.location_unit
                    FROM chunks c JOIN documents d ON d.id = c.document_id WHERE c.id IN ({','.join('?' * len(batch))})""",
                batch):
            info[found["id"]] = dict(found)
    question_terms = terms(question)
    results = []
    for chunk_id in candidate_ids:
        item = info[chunk_id]
        s = sparse.get(chunk_id, {})
        d = dense.get(chunk_id, {})
        meta = metadata_score(question_terms, item["title"], item["section"])
        final = alpha * d.get("score", 0.0) + (1 - alpha) * s.get("score", 0.0) + beta * meta
        results.append({**item, "chunk_id": chunk_id, "final_score": round(final, 4),
                        "sparse_score": round(s.get("score", 0.0), 4), "sparse_rank": s.get("rank"),
                        "bm25": round(s.get("bm25", 0.0), 3), "dense_score": round(d.get("score", 0.0), 4),
                        "dense_rank": d.get("rank"), "cosine": round(d.get("cosine", 0.0), 4), "meta_score": meta})
    results.sort(key=lambda r: (-r["final_score"], r["document_id"], r["page"], r["chunk_no"]))
    top_raw = results[: options.k]
    pages = [(r["document_id"], r["page"]) for r in top_raw]
    duplicate_ratio = round(1 - len(set(pages)) / len(pages), 3) if pages else 0.0
    if options.dedupe_pages:
        seen, unique = set(), []
        for r in results:
            key = (r["document_id"], r["page"])
            if key not in seen:
                seen.add(key)
                unique.append(r)
        results = unique
    for rank, r in enumerate(results, 1):
        r.pop("id", None)
        r["rank"] = rank
    return {"plan": plan.to_dict(), "method": options.method, "strategy": strategy, "alpha": alpha, "beta": beta,
            "results": results[: options.k], "pool_size": len(candidate_ids), "duplicate_ratio": duplicate_ratio,
            "elapsed_ms": round((time.perf_counter() - started) * 1000)}


def ranked_documents(results: list[dict]) -> list[int]:
    seen = []
    for r in results:
        if r["document_id"] not in seen:
            seen.append(r["document_id"])
    return seen
