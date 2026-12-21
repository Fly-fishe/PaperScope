"""Exploratory source-identity, condition-coverage retrieval; legacy Wiki remains a baseline."""
import time

from .. import db
from ..algorithms import evidence_selection as es, provenance
from . import evidence_graph, knowledge, retrieval, wiki_search, query_requirements


def search(conn, project_id, query, k=10, document_ids=None, selected_nodes=None, strategy=None,
           *, use_wiki=True, use_graph=True, query_weight=True, deduplicate=True, coverage_select=True,
           adaptive=True, token_budget=None, candidate_budget=None, query_mode='auto', base_method='dynamic'):
    started = time.perf_counter()
    original_query = query
    query, parsed_slots, query_metadata = query_requirements.prepare(query, query_mode)
    pool = candidate_budget or max(30, 3*k)
    budget = token_budget or k * 550
    opts = dict(strategy=strategy, k=pool, dedupe_pages=False, method=base_method)
    base = retrieval.retrieve(conn, project_id, query, retrieval.Options(document_ids=document_ids, **opts))
    slots = list({s["id"]:s for s in es.requirements(query, base["plan"]) + parsed_slots}.values())
    versions = {d["id"]: d["sha256"] for d in db.rows(conn, "SELECT id,sha256 FROM documents WHERE project_id=? AND status='indexed' AND deleted_at IS NULL", (project_id,))}
    candidates = {}
    def add(rows, source):
        for index, r in enumerate(rows, 1):
            if r["document_id"] not in versions:
                continue
            cid = r["chunk_id"]
            item = candidates.setdefault(cid, dict(r, base_score=0., expansion_score=0., retrieval_sources=[]))
            field = "base_score" if source == "original" else "expansion_score"
            item[field] = max(item[field], 1. / (1. + .12 * (index-1)))
            if source not in item["retrieval_sources"]:
                item["retrieval_sources"].append(source)
    add(base["results"], "original")
    def annotate(scope):
        for item in candidates.values():
            item["evidence_id"] = provenance.identity(item, versions[item["document_id"]])
            item["document_sha256"] = versions[item["document_id"]]
            item["requirement_scores"] = es.relevance(item, slots)
            item["graph_score"] = scope["document_scores"].get(item["document_id"], 0.)
            item["graph_path"] = scope.get("document_paths", {}).get(item["document_id"], [])
            item["wiki_score"] = 0.
            condition_score = sum(item["requirement_scores"].values()) / len(slots)
            item["condition_match"] = round(condition_score, 4)
            item["final_score"] = round(.68 * max(item["base_score"], .85 * item["expansion_score"]) + .12 * item["graph_score"] + .20 * condition_score, 4)
            item["estimated_tokens"] = max(1, (len(item["text"]) + 3) // 4)
    empty_scope = {"seed_ids": [], "document_ids": [], "document_scores": {}, "document_paths": {}, "edges": [], "node_ids": [], "visited_edges": 0, "exploratory": True}
    annotate(empty_scope)
    initial = sorted(candidates.values(), key=lambda r: (-r["final_score"], r["chunk_id"]))[:k]
    before = es.coverage(initial, slots)
    wiki = wiki_search.wiki_hits(conn, project_id, query) if use_wiki else []
    seeds = {int(i): 1. for i in selected_nodes or []}
    seen = set()
    for w in wiki:
        group = ("document", w["document_id"]) if w["document_id"] is not None else ("node", w["node_id"])
        if group in seen:
            continue
        seen.add(group)
        seeds.setdefault(w["node_id"], max(.2, w["wiki_score"]))
        if len(seeds) >= 10:
            break
    for r in base["results"][:5]:
        node = db.row(conn, "SELECT id FROM knowledge_nodes WHERE project_id=? AND document_id=? AND status='accepted' AND kind='paper'", (project_id, r["document_id"]))
        if node:
            seeds.setdefault(node["id"], .65 * candidates[r["chunk_id"]]["base_score"])
    expand = use_graph and bool(seeds) and (not adaptive or selected_nodes or any(v < .8 for v in before.values()) or base["plan"]["qtype"] != "factual")
    scope = evidence_graph.graph_scope(conn, project_id, query, seeds, query_weight=query_weight) if expand else empty_scope
    permitted = set(document_ids) if document_ids is not None else None
    related_docs = scope["document_ids"] if use_graph else list(dict.fromkeys(w["document_id"] for w in wiki if w["document_id"]))
    docs = [d for d in related_docs if permitted is None or d in permitted]
    titles = [w["title"] for w in wiki if w["kind"] in {"method","dataset","metric","topic"}][:3]
    expanded_query = query + (" " + " ".join(titles) if titles else "")
    if docs:
        extra = retrieval.retrieve(conn, project_id, expanded_query, retrieval.Options(document_ids=docs, **opts))
        add(extra["results"], "wiki_graph")
    # Promote verified anchors along traversed edges; reference bibliography anchors
    # are navigation evidence, so only non-reference anchored claims are promoted.
    anchor_ids = {}
    for edge in scope["edges"]:
        if edge["relation"] == "CITES" or not edge["anchor_id"]:
            continue
        a = knowledge.anchor_detail(conn, project_id, edge["anchor_id"])
        if not a or not a["verification"]["verified"] or (permitted is not None and a["document_id"] not in permitted):
            continue
        chunk = db.row(conn, """SELECT c.id AS chunk_id,c.document_id,c.page,c.chunk_no,c.section,c.heading,c.char_start,c.char_end,c.text,
            d.title,d.year,d.authors,d.venue,d.url,d.file_type,d.location_unit FROM chunks c JOIN documents d ON d.id=c.document_id
            WHERE c.document_id=? AND c.page=? AND c.strategy=? AND c.section!='references' AND c.char_end>? AND c.char_start<?
            ORDER BY min(c.char_end,?)-max(c.char_start,?) DESC,c.id LIMIT 1""",
            (a["document_id"],a["page"],base["strategy"],a["char_start"],a["char_end"],a["char_end"],a["char_start"]))
        if chunk:
            add([{**chunk,"final_score":0.,"sparse_score":0.,"dense_score":0.,"meta_score":0.,"cosine":0.}], "verified_anchor")
            anchor_ids[chunk["chunk_id"]] = a["id"]
    annotate(scope)
    for item in candidates.values():
        item["linked_anchor_id"] = anchor_ids.get(item["chunk_id"])
    raw = list(candidates.values())
    ranked = provenance.unique_evidence(raw) if deduplicate else raw
    ranked.sort(key=lambda r: (-r["final_score"], r["chunk_id"]))
    ranked = ranked[:pool]
    chosen, final_coverage, tokens = es.select(ranked, slots, k, budget, diverse=coverage_select)
    for rank, item in enumerate(chosen, 1):
        item["rank"] = rank
    return {**base, "method":"evidence_semantic" if base_method=="semantic" else "evidence","baseline_method":base_method,"results":chosen,"wiki_results":wiki,
            "effective_query":query,"original_query":original_query,"query_normalization":query_metadata,
            "graph_scope":scope,"expanded_query":expanded_query,"pool_size":len(ranked),
            "duplicate_ratio":round(1-len({r["evidence_id"] for r in raw})/len(raw), 4) if raw else 0.,
            "elapsed_ms":round((time.perf_counter()-started)*1000,1),"candidate_status":"exploratory",
            "evidence_trace":{"requirements":slots,"initial_coverage":before,"final_coverage":final_coverage,
                              "expanded":bool(expand),"estimated_tokens":tokens,"token_budget":budget,
                              "candidate_budget":pool,"candidate_count_before_budget":len(raw),
                              "coverage_kind":"heuristic lexical matching; not calibrated semantic support","query_normalization":query_metadata}}
