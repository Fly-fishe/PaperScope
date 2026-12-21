"""Trace reviewed Wiki blocks to original evidence and invalidate derived search records."""
from .. import db


def record_dependency(conn, page_id, anchor_id, revision, block_text):
    conn.execute("""INSERT INTO wiki_evidence_dependencies(page_id,anchor_id,added_revision,block_text)
        VALUES(?,?,?,?) ON CONFLICT(page_id,anchor_id) DO UPDATE SET
        added_revision=excluded.added_revision,block_text=excluded.block_text,status='valid',
        updated_at=datetime('now')""", (page_id, anchor_id, revision, block_text))


def refresh(conn, project_id):
    """Preserve Wiki revisions while excluding expired source snippets from current search."""
    changed = []
    deps = db.rows(conn, """SELECT w.id AS page_id,w.markdown,x.*,a.excerpt,
        (d.deleted_at IS NULL AND d.status='indexed' AND d.sha256=a.document_sha256
            AND substr(p.text,a.char_start+1,a.char_end-a.char_start)=a.excerpt) AS source_valid
        FROM wiki_evidence_dependencies x JOIN wiki_pages w ON w.id=x.page_id
        JOIN knowledge_anchors a ON a.id=x.anchor_id
        LEFT JOIN documents d ON d.id=a.document_id LEFT JOIN pages p ON p.document_id=a.document_id AND p.page=a.page
        WHERE w.project_id=?""", (project_id,))
    for dep in deps:
        present = dep["block_text"] in dep["markdown"] or dep["excerpt"] in dep["markdown"]
        status = ("valid" if dep["source_valid"] else "stale") if present else "detached"
        if status == dep["status"]:
            continue
        conn.execute("""UPDATE wiki_evidence_dependencies SET status=?,updated_at=datetime('now')
            WHERE page_id=? AND anchor_id=?""", (status, dep["page_id"], dep["anchor_id"]))
        conn.execute("DELETE FROM wiki_search_index WHERE project_id=? AND page_id=?", (project_id, dep["page_id"]))
        changed.append(dep["page_id"])
    # For anchored evidence relationships, invalidate only when the indexed source is absent
    # or the recorded source version/span no longer matches. Keep the original edge for audit.
    invalid_edges = db.rows(conn, """SELECT e.id FROM knowledge_edges e WHERE e.project_id=? AND e.status='accepted'
        AND e.anchor_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM knowledge_anchors a
        JOIN documents d ON d.id=a.document_id JOIN pages p ON p.document_id=d.id AND p.page=a.page
        WHERE a.id=e.anchor_id AND d.status='indexed' AND d.deleted_at IS NULL
          AND d.sha256=a.document_sha256 AND substr(p.text,a.char_start+1,a.char_end-a.char_start)=a.excerpt)""",
        (project_id,))
    if invalid_edges:
        conn.executemany("UPDATE knowledge_edges SET status='stale' WHERE id=?", [(e["id"],) for e in invalid_edges])
    return sorted(set(changed))


def searchable_body(conn, page_id, markdown):
    for dep in db.rows(conn, """SELECT x.block_text,a.excerpt FROM wiki_evidence_dependencies x
        JOIN knowledge_anchors a ON a.id=x.anchor_id WHERE x.page_id=? AND x.status='stale'""", (page_id,)):
        markdown = markdown.replace(dep["block_text"], "").replace(dep["excerpt"], "")
    return markdown


def dependencies(conn, page_id):
    return db.rows(conn, """SELECT x.anchor_id,x.added_revision,x.status,a.document_id,a.page,a.document_sha256
        FROM wiki_evidence_dependencies x JOIN knowledge_anchors a ON a.id=x.anchor_id
        WHERE x.page_id=? ORDER BY x.anchor_id""", (page_id,))
