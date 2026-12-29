ALTER TABLE projects ADD COLUMN name_en TEXT;
ALTER TABLE projects ADD COLUMN description_en TEXT;

UPDATE projects
SET name_en = 'Retrieval-Augmented Generation (RAG) Literature Library',
    description_en = '14 papers on retrieval and retrieval-augmented generation (2020–2024) for demonstrating the five modules.'
WHERE name = '检索增强生成（RAG）文献库' AND name_en IS NULL;

UPDATE projects
SET name_en = 'PaperScope 3.0 · RAG Research Corpus',
    description_en = 'Extended public-paper corpus; exploratory engineering test, not a frozen benchmark.'
WHERE name LIKE 'PaperScope 3.0%'
  AND description = '公开论文扩展语料；探索性工程测试，未冻结正式评测。'
  AND name_en IS NULL;
