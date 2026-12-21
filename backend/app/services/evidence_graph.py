"""Query-conditioned traversal over accepted knowledge relationships."""
from collections import defaultdict
from math import sqrt

from .. import db
from ..algorithms.text import stems

ORIGIN = {"reference": .85, "reviewed_model": .9, "metadata": .55, "wiki": .45, "user": .5}
RELATION = {"CITES": .70, "ADDRESSES": .80, "WIKI_LINK": .65, "RELATED_TO": .85}


def graph_scope(conn, project_id, question, seed_scores, *, query_weight=True, max_hops=2, limit=16, visit_budget=250):
    nodes = {n["id"]: n for n in db.rows(conn, """SELECT n.* FROM knowledge_nodes n
        LEFT JOIN documents d ON d.id=n.document_id WHERE n.project_id=? AND n.status='accepted'
        AND (n.document_id IS NULL OR (d.status='indexed' AND d.deleted_at IS NULL))""", (project_id,))}
    qterms = set(stems(question))
    scores = {i: float(s) for i, s in seed_scores.items() if i in nodes}
    adjacency = defaultdict(dict)
    # Anchor validity against the indexed source version and source span. Final citations
    # are additionally verified by reopening the physical source file.
    edges = db.rows(conn, """SELECT e.*, a.document_id AS anchor_document_id, a.page AS anchor_page
        FROM knowledge_edges e LEFT JOIN knowledge_anchors a ON a.id=e.anchor_id
        LEFT JOIN documents d ON d.id=a.document_id LEFT JOIN pages p ON p.document_id=a.document_id AND p.page=a.page
        WHERE e.project_id=? AND e.status='accepted' AND (e.anchor_id IS NULL OR
        (d.status='indexed' AND d.deleted_at IS NULL AND d.sha256=a.document_sha256
        AND substr(p.text,a.char_start+1,a.char_end-a.char_start)=a.excerpt))""", (project_id,))
    for e in edges:
        x, y = e["source_id"], e["target_id"]
        if x not in nodes or y not in nodes:
            continue
        for source, target, reverse in ((x, y, False), (y, x, True)):
            strength = ORIGIN.get(e["origin"], .35)
            if query_weight:
                strength *= RELATION.get(e["relation"], .7)
                if e["relation"] == "CITES" and reverse:
                    strength *= .8
            old = adjacency[source].get(target)
            if old is None or strength > old[0]:
                adjacency[source][target] = (strength, e)
    routes = {i: [] for i in scores}
    frontier = dict(scores)
    visited = 0
    for _ in range(max_hops):
        next_frontier = {}
        for i, source_score in sorted(frontier.items(), key=lambda x: (-x[1], x[0])):
            neighbors = []
            for dest, (strength, edge) in adjacency[i].items():
                title_terms = set(stems(nodes[dest]["title"]))
                affinity = len(qterms & title_terms) / max(1, len(title_terms))
                factor = (.5 + .5 * affinity) / sqrt(max(1, len(adjacency[dest]))) if query_weight else 1.
                neighbors.append((source_score * strength * .8 * factor, dest, edge))
            for score, dest, edge in sorted(neighbors, key=lambda x: (-x[0], x[1])):
                if visited >= visit_budget:
                    break
                visited += 1
                if score > scores.get(dest, 0):
                    scores[dest] = score
                    routes[dest] = routes[i] + [edge]
                    next_frontier[dest] = score
        frontier = next_frontier
        if not frontier or visited >= visit_budget:
            break
    docs = {}
    for n in nodes.values():
        if n["document_id"] and n["id"] in scores:
            d = n["document_id"]
            if d not in docs or scores[n["id"]] > docs[d][0]:
                docs[d] = (scores[n["id"]], n["id"])
    ranked = sorted(docs, key=lambda d: (-docs[d][0], d))[:limit]
    used = {e["id"]: e for d in ranked for e in routes[docs[d][1]]}
    return {"seed_ids": list(seed_scores), "document_ids": ranked,
            "document_scores": {d: round(docs[d][0], 5) for d in ranked},
            "document_paths": {d: [e["id"] for e in routes[docs[d][1]]] for d in ranked},
            "edges": list(used.values()), "node_ids": sorted(scores),
            "visited_edges": visited, "exploratory": True}
