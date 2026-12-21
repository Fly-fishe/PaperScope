"""Project knowledge graph and revisioned Wiki.

Metadata links describe provenance, manually created links describe user organization,
and model suggestions are never published until reviewed.
"""

from __future__ import annotations

from collections import defaultdict, deque
import json
import re
import io
import zipfile

from .. import db
from ..security import api_error
from . import citations, wiki_maintenance

KINDS = ("paper", "topic", "method", "dataset", "claim", "metric", "note")
RELATIONS = (
    "CITES",
    "USES_METHOD",
    "USES_DATASET",
    "EXTENDS",
    "ADDRESSES",
    "ASSERTS",
    "SUPPORTS",
    "REFUTES",
    "COMPARED_WITH",
    "MENTIONS",
    "HAS_LIMITATION",
    "RELATED_TO",
)
LINK = re.compile(r"\[\[([^\]\|#]+)(?:\|([^\]]+))?\]\]")
MAX_NODES = 500


def key(value: str) -> str:
    return " ".join(value.casefold().split())


def node(conn, project_id, node_id):
    found = db.row(
        conn, "SELECT * FROM knowledge_nodes WHERE id=? AND project_id=? AND status!='archived'", (node_id, project_id)
    )
    if not found:
        raise api_error(404, "node_not_found", "知识节点不存在。")
    found["properties"] = json.loads(found["properties"])
    return found


def page(conn, project_id, page_id):
    found = db.row(
        conn,
        "SELECT w.*,n.kind,n.document_id,n.status AS node_status FROM wiki_pages w JOIN knowledge_nodes n ON n.id=w.node_id WHERE w.id=? AND w.project_id=? AND n.status!='archived'",
        (page_id, project_id),
    )
    if not found:
        raise api_error(404, "wiki_not_found", "Wiki 页面不存在。")
    return found


def create_node(
    conn,
    project_id,
    kind,
    title,
    description="",
    origin="user",
    document_id=None,
    canonical_key=None,
    properties=None,
    author_id=None,
):
    title = title.strip()
    if not title or kind not in KINDS:
        raise api_error(400, "invalid_node", "请选择节点类型并填写名称。")
    canon = canonical_key or key(title)
    conn.execute(
        "INSERT OR IGNORE INTO knowledge_nodes(project_id,kind,canonical_key,title,description,document_id,properties,origin) VALUES(?,?,?,?,?,?,?,?)",
        (project_id, kind, canon, title, description, document_id, db.dumps(properties or {}), origin),
    )
    item = db.row(
        conn,
        "SELECT * FROM knowledge_nodes WHERE project_id=? AND kind=? AND canonical_key=?",
        (project_id, kind, canon),
    )
    if not db.row(conn, "SELECT id FROM wiki_pages WHERE node_id=?", (item["id"],)):
        text = f"# {title}\n\n{description or '在这里整理研究知识、证据和相关文献。'}"
        pid = conn.execute(
            "INSERT INTO wiki_pages(project_id,node_id,title,markdown) VALUES(?,?,?,?)",
            (project_id, item["id"], title, text),
        ).lastrowid
        conn.execute(
            "INSERT INTO wiki_revisions(page_id,revision,title,markdown,author_id,reason) VALUES(?,?,?,?,?,?)",
            (pid, 1, title, text, author_id, "initial"),
        )
    return item["id"]


def sync_project(conn, project_id):
    """Derive paper nodes and topic membership from actual document metadata."""
    docs = db.rows(
        conn,
        "SELECT id,title,authors,year,venue,doi,url,tags,status FROM documents WHERE project_id=? AND deleted_at IS NULL",
        (project_id,),
    )
    live_ids = {d["id"] for d in docs}
    for old in db.rows(
        conn, "SELECT id,document_id FROM knowledge_nodes WHERE project_id=? AND kind='paper'", (project_id,)
    ):
        if old["document_id"] is not None and old["document_id"] not in live_ids:
            conn.execute("UPDATE knowledge_nodes SET status='archived' WHERE id=?", (old["id"],))
    for doc in docs:
        props = {k: doc[k] for k in ("authors", "year", "venue", "doi", "url", "status")}
        tags = json.loads(doc["tags"] or "[]")
        props["tags"] = tags
        desc = " · ".join(str(doc[x]) for x in ("authors", "venue", "year") if doc[x])
        pid = create_node(
            conn, project_id, "paper", doc["title"], desc, "metadata", doc["id"], f"document:{doc['id']}", props
        )
        conn.execute(
            "UPDATE knowledge_nodes SET title=?,description=?,properties=?,status='accepted' WHERE id=?",
            (doc["title"], desc, db.dumps(props), pid),
        )
        current = {
            r[0]
            for r in conn.execute(
                "SELECT target_id FROM knowledge_edges WHERE source_id=? AND origin='metadata' AND relation='ADDRESSES'",
                (pid,),
            )
        }
        wanted = set()
        for tag in tags:
            if tag.strip():
                tid = create_node(conn, project_id, "topic", tag, "文献标签形成的研究主题。", "metadata")
                wanted.add(tid)
                conn.execute(
                    "INSERT OR IGNORE INTO knowledge_edges(project_id,source_id,target_id,relation,origin,note) VALUES(?,?,?,'ADDRESSES','metadata',?)",
                    (project_id, pid, tid, f"来自论文元数据标签：{tag}"),
                )
        for tid in current - wanted:
            conn.execute(
                "DELETE FROM knowledge_edges WHERE source_id=? AND target_id=? AND origin='metadata' AND relation='ADDRESSES'",
                (pid, tid),
            )
    wiki_maintenance.refresh(conn, project_id)
    sync_reference_edges(conn, project_id, docs)
    sync_metadata_wiki(conn, project_id, docs)
    # Resolve user links when a page becomes available.
    for p in db.rows(
        conn,
        "SELECT DISTINCT source_page_id FROM wiki_links WHERE project_id=? AND target_page_id IS NULL",
        (project_id,),
    ):
        reindex_links(conn, project_id, p["source_page_id"])


def sync_metadata_wiki(conn, project_id, docs):
    """Refresh untouched generated pages with actual article metadata and links.
    A manually edited page is left to the editor.
    """
    for p in db.rows(
        conn,
        "SELECT w.*,n.kind,n.document_id,n.description FROM wiki_pages w JOIN knowledge_nodes n ON n.id=w.node_id WHERE w.project_id=? AND n.origin='metadata' AND n.status='accepted'",
        (project_id,),
    ):
        r = db.row(
            conn, "SELECT reason,author_id FROM wiki_revisions WHERE page_id=? AND revision=?", (p["id"], p["revision"])
        )
        if not r or r["reason"] not in {"initial", "metadata_sync"} or r["author_id"] is not None:
            continue
        title = p["title"]
        chunks = [f"# {title}", p["description"]]
        if p["kind"] == "paper":
            first = db.row(
                conn,
                "SELECT page,text FROM chunks WHERE document_id=? AND strategy='structural' ORDER BY section='abstract' DESC,page,chunk_no LIMIT 1",
                (p["document_id"],),
            )
            d = next((d for d in docs if d["id"] == p["document_id"]), None)
            if d:
                title = d["title"]
                chunks = [f"# {title}", p["description"]]
                if d["doi"]:
                    chunks.append(f"**DOI** {d['doi']}")
            if first:
                chunks.extend(["## 原文摘录", "> " + first["text"], f"原文第 {first['page']} 页 · 抽取文本"])
            links = db.rows(
                conn,
                "SELECT w.id,w.title,e.relation FROM knowledge_edges e JOIN wiki_pages w ON w.node_id=e.target_id WHERE e.source_id=? AND e.origin IN ('metadata','reference') AND e.status='accepted' ORDER BY e.relation,w.title",
                (p["node_id"],),
            )
            if links:
                chunks.append("## 关联知识")
                chunks.extend(
                    f"- [[{w['id']}|{w['title']}]] ({'引用文献' if w['relation']=='CITES' else '研究主题'})"
                    for w in links
                )
        else:
            links = db.rows(
                conn,
                "SELECT w.id,w.title FROM knowledge_edges e JOIN wiki_pages w ON w.node_id=e.source_id JOIN knowledge_nodes n ON n.id=e.source_id WHERE e.target_id=? AND e.origin='metadata' AND e.status='accepted' AND n.status='accepted' ORDER BY w.title",
                (p["node_id"],),
            )
            if links:
                chunks.append("## 相关文献")
                chunks.extend(f"- [[{w['id']}|{w['title']}]]" for w in links)
        markdown = "\n\n".join(x for x in chunks if x)
        if markdown != p["markdown"] or title != p["title"]:
            save_page(conn, project_id, p["id"], title, markdown, p["revision"], None, "metadata_sync")


def sync_reference_edges(conn, project_id, docs):
    """Conservative title matching restricted to bibliography chunks, with exact source anchors."""
    indexed = [d for d in docs if d["status"] == "indexed"]
    if len(indexed) > 250:
        return
    paper_nodes = {
        r["document_id"]: r["id"]
        for r in db.rows(
            conn,
            "SELECT id,document_id FROM knowledge_nodes WHERE project_id=? AND kind='paper' AND status='accepted'",
            (project_id,),
        )
    }
    patterns = [(d["id"], re.compile(re.escape(d["title"]), re.I)) for d in indexed if len(d["title"]) >= 20]
    seen = set()
    for source in indexed:
        for chunk in db.rows(
            conn,
            "SELECT page,char_start,text FROM chunks WHERE document_id=? AND strategy='structural' AND section='references' ORDER BY page,chunk_no",
            (source["id"],),
        ):
            for other, pattern in patterns:
                pair = (source["id"], other)
                if other == source["id"] or pair in seen:
                    continue
                match = pattern.search(chunk["text"])
                if not match:
                    continue
                a = anchor(
                    conn,
                    project_id,
                    source["id"],
                    chunk["page"],
                    chunk["char_start"] + match.start(),
                    chunk["char_start"] + match.end(),
                    match.group(0),
                )
                conn.execute(
                    "INSERT INTO knowledge_edges(project_id,source_id,target_id,relation,origin,note,anchor_id) VALUES(?,?,?,'CITES','reference',?,?) ON CONFLICT(project_id,source_id,target_id,relation,origin) DO UPDATE SET anchor_id=excluded.anchor_id,status='accepted'",
                    (
                        project_id,
                        paper_nodes[source["id"]],
                        paper_nodes[other],
                        "参考文献章节中的完整标题精确匹配。",
                        a["id"],
                    ),
                )
                seen.add(pair)
    for e in db.rows(
        conn,
        "SELECT e.id,a.document_id AS s,b.document_id AS t FROM knowledge_edges e JOIN knowledge_nodes a ON a.id=e.source_id JOIN knowledge_nodes b ON b.id=e.target_id WHERE e.project_id=? AND e.origin='reference'",
        (project_id,),
    ):
        if (e["s"], e["t"]) not in seen:
            conn.execute("UPDATE knowledge_edges SET status='stale' WHERE id=?", (e["id"],))


def reindex_links(conn, project_id, page_id):
    row = db.row(conn, "SELECT * FROM wiki_pages WHERE id=? AND project_id=?", (page_id, project_id))
    if not row:
        return
    previous = {
        r["label"]: r["target_page_id"]
        for r in db.rows(conn, "SELECT label,target_page_id FROM wiki_links WHERE source_page_id=?", (page_id,))
    }
    conn.execute("DELETE FROM wiki_links WHERE source_page_id=?", (page_id,))
    conn.execute(
        "DELETE FROM knowledge_edges WHERE project_id=? AND source_id=? AND origin='wiki'", (project_id, row["node_id"])
    )
    for label in sorted({m.group(1).strip() for m in LINK.finditer(row["markdown"]) if m.group(1).strip()}):
        targets = db.rows(
            conn,
            "SELECT w.id,w.node_id FROM wiki_pages w JOIN knowledge_nodes n ON n.id=w.node_id WHERE w.project_id=? AND n.status!='archived' AND (w.title=? COLLATE NOCASE OR CAST(w.id AS TEXT)=?)",
            (project_id, label, label),
        )
        target = targets[0] if len(targets) == 1 else None
        if target is None and previous.get(label):
            target = db.row(
                conn,
                "SELECT w.id,w.node_id FROM wiki_pages w JOIN knowledge_nodes n ON n.id=w.node_id WHERE w.project_id=? AND w.id=? AND n.status!='archived'",
                (project_id, previous[label]),
            )
        conn.execute(
            "INSERT INTO wiki_links(project_id,source_page_id,target_page_id,label) VALUES(?,?,?,?)",
            (project_id, page_id, target["id"] if target else None, label),
        )
        if target and target["node_id"] != row["node_id"]:
            conn.execute(
                "INSERT OR IGNORE INTO knowledge_edges(project_id,source_id,target_id,relation,origin,note) VALUES(?,?,?,'WIKI_LINK','wiki',?)",
                (project_id, row["node_id"], target["node_id"], f"Wiki 内部链接：{label}"),
            )


def save_page(conn, project_id, page_id, title, markdown, base_revision, author_id, reason="edit"):
    p = page(conn, project_id, page_id)
    if p["revision"] != base_revision:
        raise api_error(409, "revision_conflict", "页面已更新，请重新加载最新版本。", revision=p["revision"])
    rev = base_revision + 1
    conn.execute(
        "UPDATE wiki_pages SET title=?,markdown=?,revision=?,updated_at=datetime('now') WHERE id=?",
        (title.strip(), markdown, rev, page_id),
    )
    conn.execute(
        "INSERT INTO wiki_revisions(page_id,revision,title,markdown,author_id,reason) VALUES(?,?,?,?,?,?)",
        (page_id, rev, title.strip(), markdown, author_id, reason),
    )
    # Preserve the stable ID and update explicit old-title links to the new unambiguous title.
    if title.strip() != p["title"] and p["kind"] != "paper":
        conn.execute(
            "UPDATE knowledge_nodes SET title=?,updated_at=datetime('now') WHERE id=?", (title.strip(), p["node_id"])
        )
    reindex_links(conn, project_id, page_id)
    for other in db.rows(
        conn,
        "SELECT DISTINCT source_page_id FROM wiki_links WHERE project_id=? AND (target_page_id=? OR target_page_id IS NULL)",
        (project_id, page_id),
    ):
        if other["source_page_id"] != page_id:
            reindex_links(conn, project_id, other["source_page_id"])
    return wiki_detail(conn, project_id, page_id)


def wiki_detail(conn, project_id, page_id):
    row = page(conn, project_id, page_id)
    row["evidence_dependencies"] = wiki_maintenance.dependencies(conn, page_id)
    row["links"] = db.rows(
        conn,
        "SELECT l.label,l.target_page_id,w.title FROM wiki_links l LEFT JOIN wiki_pages w ON w.id=l.target_page_id WHERE l.source_page_id=? ORDER BY l.label",
        (page_id,),
    )
    row["backlinks"] = db.rows(
        conn,
        "SELECT w.id,w.title,l.label FROM wiki_links l JOIN wiki_pages w ON w.id=l.source_page_id WHERE l.project_id=? AND l.target_page_id=? ORDER BY w.title",
        (project_id, page_id),
    )
    return row


def anchor(conn, project_id, document_id, page_number, start, end, excerpt=None):
    doc = db.row(
        conn, "SELECT * FROM documents WHERE project_id=? AND id=? AND deleted_at IS NULL", (project_id, document_id)
    )
    source = (
        db.row(conn, "SELECT text FROM pages WHERE document_id=? AND page=?", (document_id, page_number))
        if doc
        else None
    )
    if not source or start < 0 or end <= start or end > len(source["text"]):
        raise api_error(400, "invalid_anchor", "原文位置无效。")
    text = source["text"][start:end]
    if excerpt is not None and excerpt != text:
        raise api_error(400, "anchor_mismatch", "证据摘录与原文不一致。")
    conn.execute(
        "INSERT OR IGNORE INTO knowledge_anchors(project_id,document_id,document_sha256,page,char_start,char_end,excerpt) VALUES(?,?,?,?,?,?,?)",
        (project_id, document_id, doc["sha256"], page_number, start, end, text),
    )
    return db.row(
        conn,
        "SELECT * FROM knowledge_anchors WHERE project_id=? AND document_id=? AND document_sha256=? AND page=? AND char_start=? AND char_end=?",
        (project_id, document_id, doc["sha256"], page_number, start, end),
    )


def anchor_detail(conn, project_id, anchor_id):
    if not anchor_id:
        return None
    a = db.row(
        conn,
        "SELECT a.*,d.title AS document_title,d.file_type,d.location_unit FROM knowledge_anchors a JOIN documents d ON d.id=a.document_id WHERE a.project_id=? AND a.id=?",
        (project_id, anchor_id),
    )
    if a:
        doc = db.row(conn, "SELECT * FROM documents WHERE id=?", (a["document_id"],))
        a["verification"] = citations.verify(doc, a)
    return a


def edge_detail(conn, project_id, edge_id):
    e = db.row(conn, "SELECT * FROM knowledge_edges WHERE project_id=? AND id=?", (project_id, edge_id))
    if not e:
        raise api_error(404, "edge_not_found", "关系不存在。")
    e["source"] = node(conn, project_id, e["source_id"])
    e["target"] = node(conn, project_id, e["target_id"])
    e["evidence"] = anchor_detail(conn, project_id, e["anchor_id"])
    return e


def graph(conn, project_id, seed=None, hops=1, limit=200, kinds=None, types=None):
    ns = db.rows(
        conn,
        "SELECT n.*,w.id AS wiki_id FROM knowledge_nodes n LEFT JOIN wiki_pages w ON w.node_id=n.id WHERE n.project_id=? AND n.status!='archived' ORDER BY n.kind='paper' DESC,n.id",
        (project_id,),
    )
    for n in ns:
        n["properties"] = json.loads(n["properties"])
    active = {n["id"] for n in ns}
    es = [
        e
        for e in db.rows(
            conn, "SELECT * FROM knowledge_edges WHERE project_id=? AND status='accepted' ORDER BY id", (project_id,)
        )
        if e["source_id"] in active and e["target_id"] in active
    ]
    if types:
        es = [e for e in es if e["relation"] in types]
    if seed is not None:
        node(conn, project_id, seed)
        selected = {seed}
        for _ in range(hops):
            selected |= {e["target_id"] for e in es if e["source_id"] in selected} | {
                e["source_id"] for e in es if e["target_id"] in selected
            }
        ns = [n for n in ns if n["id"] in selected]
        ns.sort(key=lambda n: n["id"] != seed)
    if kinds:
        ns = [n for n in ns if n["kind"] in kinds or n["id"] == seed]
    total = len(ns)
    ns = ns[:limit]
    ids = {n["id"] for n in ns}
    es = [e for e in es if e["source_id"] in ids and e["target_id"] in ids]
    return {
        "nodes": ns,
        "edges": es[:1500],
        "total_nodes": total,
        "total_edges": len(es),
        "truncated": total > limit or len(es) > 1500,
    }


def paths(conn, project_id, source, target, hops=3):
    node(conn, project_id, source)
    node(conn, project_id, target)
    g = graph(conn, project_id, limit=MAX_NODES)
    adjacent = defaultdict(list)
    for e in g["edges"]:
        adjacent[e["source_id"]].append((e["target_id"], e))
        adjacent[e["target_id"]].append((e["source_id"], e))
    queue = deque([(source, [], [source])])
    best = {source: 0}
    while queue:
        here, edges, seen = queue.popleft()
        if here == target:
            return {"found": True, "edges": edges, "node_ids": seen}
        if len(edges) >= hops:
            continue
        for dest, e in adjacent[here]:
            distance = len(edges) + 1
            if dest not in seen and distance < best.get(dest, 999):
                best[dest] = distance
                queue.append((dest, edges + [e], seen + [dest]))
    return {"found": False, "edges": [], "node_ids": []}


def export_vault(conn, project_id):
    pages = db.rows(
        conn,
        "SELECT w.*,n.kind FROM wiki_pages w JOIN knowledge_nodes n ON n.id=w.node_id WHERE w.project_id=? AND n.status!='archived' ORDER BY w.id",
        (project_id,),
    )
    filenames = {p["id"]: f"{p['kind']}/{re.sub(r'[^\w\- ]','_',p['title'])[:70]}-{p['id']}.md" for p in pages}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "00-index.md",
            "# PaperScope 知识库\n\n" + "\n".join(f"- [[{filenames[p['id']][:-3]}|{p['title']}]]" for p in pages),
        )
        for p in pages:
            links = {
                l["label"]: l["target_page_id"]
                for l in db.rows(conn, "SELECT label,target_page_id FROM wiki_links WHERE source_page_id=?", (p["id"],))
            }

            def replace(m):
                target = links.get(m.group(1).strip())
                return f"[[{filenames[target][:-3]}|{m.group(2) or m.group(1)}]]" if target in filenames else m.group(0)

            front = f"---\nid: {p['id']}\ntype: {p['kind']}\nrevision: {p['revision']}\n---\n\n"
            archive.writestr(filenames[p["id"]], front + LINK.sub(replace, p["markdown"]))
        archive.writestr(
            "manifest.json",
            db.dumps(
                {
                    "project_id": project_id,
                    "pages": [{"id": p["id"], "revision": p["revision"], "path": filenames[p["id"]]} for p in pages],
                }
            ),
        )
    return buffer.getvalue()


def graph_scope(conn, project_id, question, selected_nodes=None, limit=12):
    """Bounded, provenance-aware graph exploration. Candidate method, not calibrated."""
    g = graph(conn, project_id, limit=MAX_NODES)
    q = key(question)
    by_id = {n["id"]: n for n in g["nodes"]}
    seeds = [i for i in (selected_nodes or []) if i in by_id]
    if not seeds:
        query_terms = set(re.findall(r"[\w-]{3,}", q))
        matches = []
        for n in g["nodes"]:
            name = key(n["title"])
            terms = set(re.findall(r"[\w-]{3,}", name))
            overlap = len(terms & query_terms) / max(1, len(terms))
            score = 1.0 if len(name) >= 3 and name in q else overlap
            if score >= 0.5:
                matches.append((score, n["id"]))
        seeds = [i for _, i in sorted(matches, reverse=True)[:5]]
    adjacency = defaultdict(list)
    weights = {"reference": 0.85, "reviewed_model": 0.9, "metadata": 0.55, "wiki": 0.45, "user": 0.5}
    for e in g["edges"]:
        if e["anchor_id"]:
            proof = anchor_detail(conn, project_id, e["anchor_id"])
            if not proof or not proof["verification"]["verified"]:
                continue
        adjacency[e["source_id"]].append((e["target_id"], e))
        adjacency[e["target_id"]].append((e["source_id"], e))
    scores = {i: 1.0 for i in seeds}
    routes = {i: [] for i in seeds}
    frontier = list(seeds)
    for _ in range(2):
        next_frontier = set()
        for i in frontier:
            for dest, e in adjacency[i]:
                score = scores[i] * weights.get(e["origin"], 0.35) * 0.8
                if score > scores.get(dest, 0):
                    scores[dest] = score
                    routes[dest] = routes[i] + [e]
                    next_frontier.add(dest)
        frontier = list(next_frontier)
    ranked_docs = sorted(
        ((scores[n["id"]], n["document_id"], n["id"]) for n in g["nodes"] if n["id"] in scores and n["document_id"]),
        reverse=True,
    )[:limit]
    used = {e["id"]: e for _, _, nid in ranked_docs for e in routes[nid]}
    return {
        "seed_ids": seeds,
        "document_ids": [d for _, d, _ in ranked_docs],
        "document_scores": {d: round(score, 4) for score, d, _ in ranked_docs},
        "edges": list(used.values())[:40],
        "node_ids": sorted(scores),
        "exploratory": True,
    }


def graph_retrieve(conn, project_id, question, selected_nodes=None, document_ids=None, k=10):
    from .retrieval import retrieve, Options

    scope = graph_scope(conn, project_id, question, selected_nodes)
    pool_size = max(20, k * 2)
    baseline = retrieve(
        conn, project_id, question, Options(method="dynamic", k=pool_size, document_ids=document_ids or None)
    )
    candidates = {r["chunk_id"]: r for r in baseline["results"]}
    expanded = [d for d in scope["document_ids"] if not document_ids or d in document_ids]
    if expanded and not document_ids:
        graph_hits = retrieve(conn, project_id, question, Options(method="dynamic", k=pool_size, document_ids=expanded))
        for r in graph_hits["results"]:
            candidates.setdefault(r["chunk_id"], r)
    for r in candidates.values():
        r["base_score"] = r["final_score"]
        r["graph_score"] = scope["document_scores"].get(r["document_id"], 0)
        r["final_score"] = (
            round(0.85 * r["base_score"] + 0.15 * r["graph_score"], 4) if scope["seed_ids"] else r["base_score"]
        )
    ranked = sorted(candidates.values(), key=lambda r: (-r["final_score"], r["document_id"], r["page"]))
    for rank, r in enumerate(ranked[:k], 1):
        r["rank"] = rank
    result = {
        **baseline,
        "method": "graph_exploratory",
        "results": ranked[:k],
        "pool_size": len(candidates),
        "graph_scope": scope,
    }
    return scope, result
