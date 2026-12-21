CREATE TABLE wiki_evidence_dependencies (
    page_id INTEGER NOT NULL REFERENCES wiki_pages(id) ON DELETE CASCADE,
    anchor_id INTEGER NOT NULL REFERENCES knowledge_anchors(id) ON DELETE CASCADE,
    added_revision INTEGER NOT NULL,
    block_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'valid' CHECK(status IN ('valid','stale','detached')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY(page_id,anchor_id)
);
CREATE INDEX wiki_dependencies_anchor ON wiki_evidence_dependencies(anchor_id);
