"""Download public research PDFs and index them in a separate exploratory project."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import db
from app.services import ingest
from app.config import settings

DIR = ROOT / "data" / "dev_v2" / "expanded_corpus"
PAPERS = [
    ("acl", "2025.naacl-long.449", ["Graph RAG", "Evidence retrieval"]),
    ("acl", "2025.findings-emnlp.568", ["Graph RAG", "Incremental retrieval"]),
    ("acl", "2024.findings-acl.137", ["Dense retrieval", "Multilingual retrieval"]),
    ("acl", "2021.naacl-main.365", ["Scientific QA", "Evidence retrieval"]),
    ("acl", "2020.emnlp-main.609", ["Scientific QA", "Fact verification"]),
    ("acl", "2022.findings-emnlp.347", ["Scientific QA", "Fact verification"]),
    ("acl", "2020.bionlp-1.13", ["Scientific QA", "Evidence inference"]),
    ("acl", "2021.eacl-main.234", ["Evidence retrieval", "Multi-hop QA"]),
    ("acl", "2025.naacl-long.22", ["Scientific QA", "Evidence retrieval"]),
    ("acl", "2026.groundlm-1.81", ["Scientific QA", "Evidence retrieval"]),
    ("arxiv", "2404.16130", ["Graph RAG", "Retrieval augmented generation"]),
    ("arxiv", "2403.14403", ["Adaptive retrieval", "Retrieval augmented generation"]),
    ("arxiv", "2401.18059", ["Hierarchical retrieval", "Retrieval augmented generation"]),
    ("arxiv", "2005.11401", ["Retrieval augmented generation", "Question answering"]),
    ("arxiv", "2109.01652", ["Instruction tuning", "Generalization"]),
    ("arxiv", "2112.09118", ["Dense retrieval", "Retriever training"]),
    ("arxiv", "2004.12832", ["Late interaction", "Dense retrieval"]),
    ("arxiv", "2310.11511", ["Adaptive retrieval", "Retrieval augmented generation"]),
    ("arxiv", "2401.15884", ["Adaptive retrieval", "Retrieval augmented generation"]),
    ("arxiv", "2405.14831", ["Graph RAG", "Multi-hop QA"]),
    ("arxiv", "2502.14802", ["Graph RAG", "Multi-hop QA"]),
    ("arxiv", "2409.13740", ["Scientific QA", "Evidence retrieval"]),
    ("arxiv", "2408.08921", ["Graph RAG", "Survey"]),
    ("arxiv", "2411.14199", ["Scientific QA", "Evidence retrieval"]),
    ("arxiv", "2407.01219", ["Retrieval augmented generation", "Evaluation"]),
]

class CitationMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.fields = {}
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "meta" and values.get("name", "").startswith("citation_"):
            self.fields.setdefault(values["name"], []).append(values.get("content", ""))

def metadata(html, name):
    parser = CitationMetadata()
    parser.feed(html)
    return parser.fields.get(name, [])

def fetch(item):
    provider, ident, tags = item
    key = provider + "-" + ident
    url = f"https://aclanthology.org/{ident}/" if provider == "acl" else f"https://arxiv.org/abs/{ident}"
    pdf = f"https://aclanthology.org/{ident}.pdf" if provider == "acl" else f"https://arxiv.org/pdf/{ident}"
    dest = DIR / (key + ".pdf")
    manifest = DIR / (key + ".json")
    try:
        if dest.exists() and manifest.exists():
            record = json.loads(manifest.read_text(encoding="utf-8"))
            if sha256(dest.read_bytes()).hexdigest() == record["sha256"]:
                return record
        with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "PaperScope research corpus (public source)"}) as client:
            page = client.get(url)
            page.raise_for_status()
            title = metadata(page.text, "citation_title")[0]
            authors = metadata(page.text, "citation_author")
            date = metadata(page.text, "citation_publication_date") or metadata(page.text, "citation_date")
            year = int(date[0][:4]) if date and date[0][:4].isdigit() else int(ident[:4]) if provider == "acl" else 2000 + int(ident[:2])
            response = client.get(pdf)
            response.raise_for_status()
            content = response.content
            if not content.startswith(b"%PDF") or len(content) > settings.max_upload_bytes:
                raise ValueError("invalid PDF or exceeds upload limit")
            dest.write_bytes(content)
            record = dict(key=key, file=dest.name, title=title, authors=", ".join(authors), year=year, venue="ACL Anthology" if provider=="acl" else "arXiv", url=url, pdf_url=pdf, tags=tags, sha256=sha256(content).hexdigest())
            manifest.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Downloaded", key, title, flush=True)
        return record
    except Exception as exc:
        print("Unavailable", key, type(exc).__name__, flush=True)
        return None

def main():
    DIR.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=5) as executor:
        additions = [record for record in executor.map(fetch, PAPERS) if record]
    records = [(settings.demo_papers_dir, p) for p in ingest.load_manifest()] + [(DIR, p) for p in additions]
    with db.session() as conn:
        db.migrate(conn)
        user = db.row(conn, "SELECT id FROM users WHERE email=?", (settings.demo_email,))
        if not user:
            raise RuntimeError("Start PaperScope at least once to initialize demo account")
        name = "PaperScope 3.0 · RAG 科研开发文献库"
        project = db.row(conn, "SELECT id FROM projects WHERE name=? AND owner_id=?", (name, user["id"]))
        if not project:
            project_id = conn.execute(
                "INSERT INTO projects(name,description,owner_id,name_en,description_en) VALUES(?,?,?,?,?)",
                (name, "公开论文扩展语料；探索性工程测试，未冻结正式评测。", user["id"],
                 "PaperScope 3.0 · RAG Research Corpus", "Extended public-paper corpus; exploratory engineering test, not a frozen benchmark."),
            ).lastrowid
            conn.execute("INSERT INTO project_members(project_id,user_id,role) VALUES(?,?,'owner')", (project_id,user["id"]))
        else:
            project_id = project["id"]
        known = {row["sha256"] for row in db.rows(conn, "SELECT sha256 FROM documents WHERE project_id=? AND deleted_at IS NULL", (project_id,))}
        tasks = []
        for directory, record in records:
            path = directory / record["file"]
            if not path.exists() or record["sha256"] in known:
                continue
            if sha256(path.read_bytes()).hexdigest() != record["sha256"]:
                raise ValueError("source checksum mismatch: " + record["file"])
            _, task = ingest.create_document(conn, project_id, user["id"], path.name, path.read_bytes(), record)
            known.add(record["sha256"])
            tasks.append(task)
        tasks.extend(row["id"] for row in db.rows(conn,"SELECT id FROM document_tasks WHERE project_id=? AND status='queued'", (project_id,)) if row["id"] not in tasks)
    print("Project", project_id, "downloaded", len(additions), "queued", len(tasks), flush=True)
    if tasks:
        ingest.run_tasks(tasks)
    with db.session() as conn:
        print(db.rows(conn, "SELECT status,COUNT(*) AS n,SUM(pages) AS pages FROM documents WHERE project_id=? GROUP BY status", (project_id,)), flush=True)
    (DIR / "manifest.json").write_text(json.dumps(additions, ensure_ascii=False, indent=2), encoding="utf-8")

if __name__ == "__main__":
    main()
