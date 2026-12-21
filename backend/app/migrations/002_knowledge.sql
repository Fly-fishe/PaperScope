CREATE TABLE knowledge_nodes (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('paper','topic','method','dataset','claim','metric','note')),
 canonical_key TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
 document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE, properties TEXT NOT NULL DEFAULT '{}',
 origin TEXT NOT NULL DEFAULT 'user', status TEXT NOT NULL DEFAULT 'accepted',
 updated_at TEXT NOT NULL DEFAULT (datetime('now')),
 UNIQUE(project_id,kind,canonical_key), UNIQUE(project_id,id)
);
CREATE TABLE knowledge_edges (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 source_id INTEGER NOT NULL, target_id INTEGER NOT NULL, relation TEXT NOT NULL,
 origin TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'accepted', note TEXT NOT NULL DEFAULT '',
 anchor_id INTEGER REFERENCES knowledge_anchors(id) ON DELETE SET NULL,
 updated_at TEXT NOT NULL DEFAULT (datetime('now')),
 FOREIGN KEY(project_id,source_id) REFERENCES knowledge_nodes(project_id,id) ON DELETE CASCADE,
 FOREIGN KEY(project_id,target_id) REFERENCES knowledge_nodes(project_id,id) ON DELETE CASCADE,
 UNIQUE(project_id,source_id,target_id,relation,origin)
);
CREATE TABLE knowledge_anchors (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 document_sha256 TEXT NOT NULL, page INTEGER NOT NULL, char_start INTEGER NOT NULL,
 char_end INTEGER NOT NULL, excerpt TEXT NOT NULL,
 UNIQUE(project_id,document_id,document_sha256,page,char_start,char_end)
);
CREATE TABLE wiki_pages (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 node_id INTEGER NOT NULL UNIQUE REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
 title TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
 markdown TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT (datetime('now')),
 UNIQUE(project_id,id)
);
CREATE TABLE wiki_revisions (
 page_id INTEGER NOT NULL REFERENCES wiki_pages(id) ON DELETE CASCADE, revision INTEGER NOT NULL,
 title TEXT NOT NULL, markdown TEXT NOT NULL, author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
 reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT (datetime('now')),
 PRIMARY KEY(page_id,revision)
);
CREATE TABLE wiki_links (
 project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 source_page_id INTEGER NOT NULL, target_page_id INTEGER, label TEXT NOT NULL,
 FOREIGN KEY(project_id,source_page_id) REFERENCES wiki_pages(project_id,id) ON DELETE CASCADE,
 FOREIGN KEY(project_id,target_page_id) REFERENCES wiki_pages(project_id,id) ON DELETE CASCADE,
 UNIQUE(source_page_id,label)
);
CREATE TABLE reader_notes (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 anchor_id INTEGER REFERENCES knowledge_anchors(id) ON DELETE SET NULL,
 body TEXT NOT NULL, color TEXT NOT NULL DEFAULT 'amber', created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE reading_state (
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
 page INTEGER NOT NULL DEFAULT 1, favorite INTEGER NOT NULL DEFAULT 0,
 updated_at TEXT NOT NULL DEFAULT (datetime('now')), PRIMARY KEY(user_id,document_id)
);
CREATE TABLE knowledge_jobs (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES users(id), kind TEXT NOT NULL, state TEXT NOT NULL,
 payload TEXT NOT NULL DEFAULT '{}', result TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '',
 progress INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE knowledge_proposals (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 job_id INTEGER REFERENCES knowledge_jobs(id) ON DELETE SET NULL, kind TEXT NOT NULL,
 payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', reason TEXT NOT NULL DEFAULT '',
 reviewer_id INTEGER REFERENCES users(id), created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE graph_views (
 id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, title TEXT NOT NULL, config TEXT NOT NULL,
 UNIQUE(project_id,user_id,title)
);
CREATE INDEX kg_nodes_project ON knowledge_nodes(project_id,kind,status);
CREATE INDEX kg_edges_src ON knowledge_edges(project_id,source_id,status);
CREATE INDEX kg_edges_dst ON knowledge_edges(project_id,target_id,status);
CREATE INDEX kg_wiki_project ON wiki_pages(project_id);
CREATE INDEX kg_links_target ON wiki_links(project_id,target_page_id);
CREATE INDEX kg_jobs_project ON knowledge_jobs(project_id,state);
CREATE INDEX kg_proposals_project ON knowledge_proposals(project_id,state);
