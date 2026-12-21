CREATE TABLE review_revisions (
    review_id INTEGER NOT NULL REFERENCES review_runs(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    draft TEXT NOT NULL,
    author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY(review_id, revision)
);
INSERT INTO review_revisions(review_id,revision,draft,author_id,created_at)
SELECT id,1,draft,user_id,updated_at FROM review_runs;
