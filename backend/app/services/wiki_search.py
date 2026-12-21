"""Revision-aware Wiki retrieval and source-grounded literature fusion.

Wiki matches guide navigation and retrieval; only document chunks serve as original
evidence. The weights are exploratory and are not a validated accuracy improvement.
"""

from __future__ import annotations

import re
import time

from .. import db
from . import knowledge as kg, retrieval, wiki_maintenance

WORD = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]*|[\u3400-\u9fff]+")
STOP = {
    "the",
    "is",
    "a",
    "an",
    "of",
    "for",
    "and",
    "to",
    "in",
    "what",
    "how",
    "does",
    "can",
    "with",
    "on",
    "are",
    "by",
    "this",
    "that",
}


def tokens(text):
    result = []
    for m in WORD.findall(text.casefold()):
        if m[0] >= "\u3400" and m[0] <= "\u9fff":
            result.extend(m[i : i + 2] for i in range(max(1, len(m) - 1)))
        elif m not in STOP and len(m) >= 2:
            result.append(m)
    return result


def sync_index(conn, project_id):
    """Refresh missing or changed revisions in the same transaction as search."""
    wiki_maintenance.refresh(conn, project_id)
    stale = db.rows(conn,
        """SELECT i.page_id FROM wiki_search_index i WHERE i.project_id=? AND NOT EXISTS (
            SELECT 1 FROM wiki_pages w JOIN knowledge_nodes n ON n.id=w.node_id
            WHERE w.id=i.page_id AND w.project_id=? AND n.status='accepted' AND w.revision=i.revision)""",
        (project_id, project_id))
    if stale:
        conn.executemany("DELETE FROM wiki_search_index WHERE project_id=? AND page_id=?",
                         [(project_id, w["page_id"]) for w in stale])
    rows = db.rows(
        conn,
        """SELECT w.id,w.title,w.markdown,w.revision FROM wiki_pages w
        JOIN knowledge_nodes n ON n.id=w.node_id
        WHERE w.project_id=? AND n.status='accepted' AND NOT EXISTS (
          SELECT 1 FROM wiki_search_index i WHERE i.page_id=w.id AND i.project_id=w.project_id AND i.revision=w.revision)""",
        (project_id,),
    )
    for w in rows:
        conn.execute(
            "INSERT INTO wiki_search_index(project_id,page_id,revision,title,body) VALUES(?,?,?,?,?)",
            (project_id, w["id"], w["revision"], " ".join(tokens(w["title"])), " ".join(tokens(wiki_maintenance.searchable_body(conn, w["id"], w["markdown"])))),
        )


def wiki_hits(conn, project_id, query, limit=8):
    sync_index(conn, project_id)
    terms = list(dict.fromkeys(tokens(query)))[:40]
    if not terms:
        return []
    match = " OR ".join('"' + t.replace('"', '""') + '"' for t in terms)
    found = db.rows(
        conn,
        """SELECT w.id,w.node_id,w.title,w.markdown,w.revision,n.kind,n.document_id,
        bm25(wiki_search_index,0,0,0,3.5,1.0) AS distance
        FROM wiki_search_index JOIN wiki_pages w ON w.id=wiki_search_index.page_id
        JOIN knowledge_nodes n ON n.id=w.node_id
        WHERE wiki_search_index MATCH ? AND wiki_search_index.project_id=? AND w.project_id=? AND n.status='accepted'
        ORDER BY distance,w.id LIMIT ?""",
        (match, project_id, project_id, limit),
    )
    for rank, w in enumerate(found, 1):
        md = wiki_maintenance.searchable_body(conn, w["id"], w.pop("markdown"))
        lower = md.casefold()
        offsets = [lower.find(t) for t in terms if lower.find(t) >= 0]
        start = max(0, min(offsets) - 45) if offsets else 0
        w["snippet"] = md[start : start + 300]
        w["rank"] = rank
        w["wiki_score"] = round(1 / rank, 4)
        w["matched_terms"] = [t for t in terms if t in lower or t in w["title"].casefold()]
        w["source"] = "wiki_revision"
    return found


def integrated_search(conn, project_id, query, method="dynamic", k=10, document_ids=None, selected_nodes=None):
    started = time.perf_counter()
    wiki = wiki_hits(conn, project_id, query)
    seeds = list(dict.fromkeys((selected_nodes or []) + [w["node_id"] for w in wiki[:5]]))[:10]
    scope = kg.graph_scope(conn, project_id, query, seeds or None)
    permitted = None if document_ids is None else set(document_ids)
    expanded = [d for d in scope["document_ids"] if permitted is None or d in permitted]
    pool = max(20, k * 2)
    base = retrieval.retrieve(
        conn, project_id, query, retrieval.Options(method=method, k=pool, document_ids=document_ids)
    )
    direct = {r["chunk_id"]: i for i, r in enumerate(base["results"], 1)}
    candidates = {r["chunk_id"]: r.copy() for r in base["results"]}
    # The original query is retained. Wiki-derived concept titles provide a bounded expansion.
    titles = [w["title"] for w in wiki if w["kind"] in {"topic", "method", "dataset", "metric"}][:3]
    expansion = query + (" " + " ".join(titles) if titles else "")
    graph_ranks = {}
    if expanded:
        extra = retrieval.retrieve(
            conn, project_id, expansion, retrieval.Options(method=method, k=pool, document_ids=expanded)
        )
        for rank, r in enumerate(extra["results"], 1):
            candidates.setdefault(r["chunk_id"], r.copy())
            graph_ranks[r["chunk_id"]] = rank
    anchor_ids = {}
    if seeds:
        placeholders = ",".join("?" for _ in seeds)
        edges = db.rows(
            conn,
            f"SELECT DISTINCT anchor_id FROM knowledge_edges WHERE project_id=? AND status='accepted' AND anchor_id IS NOT NULL AND (source_id IN ({placeholders}) OR target_id IN ({placeholders})) ORDER BY id LIMIT 20",
            (project_id, *seeds, *seeds),
        )
        for edge in edges:
            a = kg.anchor_detail(conn, project_id, edge["anchor_id"])
            if (
                not a
                or not a["verification"]["verified"]
                or (permitted is not None and a["document_id"] not in permitted)
            ):
                continue
            chunk = db.row(
                conn,
                """SELECT c.id AS chunk_id,c.document_id,c.page,c.chunk_no,c.section,c.heading,c.char_start,c.char_end,c.text,
                 d.title,d.year,d.authors,d.venue,d.url,d.file_type,d.location_unit FROM chunks c JOIN documents d ON d.id=c.document_id
                 WHERE d.project_id=? AND d.status='indexed' AND c.document_id=? AND c.page=? AND c.strategy=?
                    AND c.char_end>? AND c.char_start<?
                 ORDER BY min(c.char_end,?)-max(c.char_start,?) DESC LIMIT 1""",
                (
                    project_id,
                    a["document_id"],
                    a["page"],
                    base["strategy"],
                    a["char_start"],
                    a["char_end"],
                    a["char_end"],
                    a["char_start"],
                ),
            )
            if chunk:
                cid = chunk["chunk_id"]
                candidates.setdefault(
                    cid,
                    {
                        **chunk,
                        "final_score": 0.0,
                        "sparse_score": 0.0,
                        "dense_score": 0.0,
                        "meta_score": 0.0,
                        "cosine": 0.0,
                    },
                )
                graph_ranks[cid] = min(graph_ranks.get(cid, 999), len(anchor_ids) + 1)
                anchor_ids[cid] = a["id"]
    wiki_doc = {}
    for w in wiki:
        if w["document_id"] is not None:
            wiki_doc[w["document_id"]] = max(wiki_doc.get(w["document_id"], 0), w["wiki_score"])
    for cid, r in candidates.items():
        d = r["document_id"]
        r["base_score"] = r["final_score"]
        r["wiki_score"] = wiki_doc.get(d, 0.0)
        r["graph_score"] = scope["document_scores"].get(d, 0.0)
        r["retrieval_sources"] = (
            (["original"] if cid in direct else [])
            + (["wiki_graph"] if cid in graph_ranks else [])
            + (["verified_anchor"] if cid in anchor_ids else [])
        )
        r["linked_anchor_id"] = anchor_ids.get(cid)
        if expanded or anchor_ids:
            r["final_score"] = round(
                0.7 * (1 / (1 + (direct[cid] - 1) * 0.12) if cid in direct else 0)
                + 0.3 * (1 / (1 + (graph_ranks[cid] - 1) * 0.12) if cid in graph_ranks else 0),
                4,
            )
        else:
            r["final_score"] = r["base_score"]
    ordered = sorted(candidates.values(), key=lambda r: (-r["final_score"], r["document_id"], r["page"]))
    top = ordered[:k]
    duplicate_ratio = round(1 - len({(r["document_id"], r["page"]) for r in top}) / len(top), 3) if top else 0.0
    ranked = []
    seen = set()
    for r in ordered:
        page_key = (r["document_id"], r["page"])
        if page_key in seen:
            continue
        seen.add(page_key)
        ranked.append(r)
        if len(ranked) >= k:
            break
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    return {
        **base,
        "method": "wiki",
        "baseline_method": method,
        "results": ranked,
        "wiki_results": wiki,
        "graph_scope": scope,
        "expanded_query": expansion,
        "pool_size": len(candidates),
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "duplicate_ratio": duplicate_ratio,
        "candidate_status": "exploratory",
    }
