CREATE VIRTUAL TABLE wiki_search_index USING fts5(
    project_id UNINDEXED, page_id UNINDEXED, revision UNINDEXED, title, body,
    tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER wiki_search_delete AFTER DELETE ON wiki_pages BEGIN
    DELETE FROM wiki_search_index WHERE page_id=OLD.id;
END;
CREATE TRIGGER wiki_search_update AFTER UPDATE OF revision, title, markdown ON wiki_pages BEGIN
    DELETE FROM wiki_search_index WHERE page_id=OLD.id;
END;
