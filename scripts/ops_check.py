"""Non-functional verification for PaperScope: migrations, backup/restore, concurrency and performance.

    python scripts/ops_check.py [--base http://127.0.0.1:8011] [--live-db data/dev_v2/app.sqlite3]

Run against a live server with demo data loaded. Creates and removes temporary users/projects.
"""
import argparse
import concurrent.futures
import json
import os
import random
import shutil
import sqlite3
import statistics
import string
import sys
import tempfile
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8011/api/v1"
ROOT = Path(__file__).resolve().parents[1]
RESULTS_FILE = Path(__file__).with_name("ops_check_results.json")
results = []


def check(cid, desc, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    results.append({"id": cid, "desc": desc, "status": status, "detail": str(detail)[:400]})
    print(f"{status} {cid} {desc}" + (f" :: {detail}" if (detail and not cond) else ""))


def code(r):
    try:
        return r.json().get("error", {}).get("code", "")
    except Exception:
        return ""


def migration_checks(tmp: Path):
    old_data_dir = os.environ.get("DATA_DIR")
    old_db_path = os.environ.get("DB_PATH")
    os.environ["DATA_DIR"] = str(tmp)
    os.environ["DB_PATH"] = str(tmp / "legacy.sqlite3")
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        from app import db as appdb
        from app.services import knowledge as kg

        legacy = tmp / "legacy.sqlite3"
        conn = sqlite3.connect(legacy, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript((ROOT / "backend/app/migrations/001_init.sql").read_text(encoding="utf-8"))
        conn.executescript("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, "
                           "applied_at TEXT NOT NULL DEFAULT (datetime('now')));"
                           "INSERT INTO schema_migrations(version) VALUES ('001_init');")
        conn.execute("INSERT INTO users(id,username,email,password_hash) VALUES(1,'demo','demo@example.com','x')")
        conn.execute("INSERT INTO projects(id,name,owner_id) VALUES(1,'Legacy RAG',1)")
        conn.execute("INSERT INTO project_members VALUES(1,1,'owner')")
        conn.execute("INSERT INTO documents(id,project_id,title,file_name,storage_name,file_type,sha256,size_bytes,pages,status) "
                     "VALUES(1,1,'Dense Retrieval','dense.txt','legacy-dense.txt','text/plain','abc123',120,1,'indexed')")
        conn.execute("INSERT INTO document_tasks(id,document_id,project_id,kind,status) VALUES(1,1,1,'index','completed')")
        conn.execute("INSERT INTO pages(document_id,page,text) VALUES(1,1,'Dense retrieval encodes queries and passages.')")
        conn.execute("INSERT INTO chunks(id,document_id,project_id,strategy,page,chunk_no,char_start,char_end,n_words,text) "
                     "VALUES(1,1,1,'structural',1,1,0,42,7,'Dense retrieval encodes queries and passages.')")
        conn.execute("INSERT INTO chunks_fts(text,chunk_id,project_id,strategy) VALUES('Dense retrieval encodes queries and passages.',1,1,'structural')")
        conn.execute("INSERT INTO conversations(id,project_id,user_id,title) VALUES(1,1,1,'legacy chat')")
        conn.execute("INSERT INTO messages(id,conversation_id,project_id,role,content,status) VALUES(1,1,1,'assistant','answer','answered')")
        conn.execute("INSERT INTO evidence(id,project_id,message_id,document_id,document_sha256,document_title,chunk_id,page,char_start,char_end,excerpt,rank) "
                     "VALUES('e1',1,1,1,'abc123','Dense Retrieval',1,1,0,42,'Dense retrieval encodes queries and passages.',1)")
        conn.execute("INSERT INTO citations(message_id,statement_index,marker,evidence_id,verified) VALUES(1,0,1,'e1',1)")
        conn.execute("INSERT INTO feedback(message_id,user_id,rating) VALUES(1,1,5)")
        conn.execute("INSERT INTO audit_log(user_id,project_id,action) VALUES(1,1,'legacy')")
        conn.commit()
        before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("users", "projects", "documents", "pages", "chunks", "conversations", "messages", "evidence", "citations", "feedback")}

        done = appdb.migrate(conn)
        conn.commit()
        expected = ["002_knowledge", "003_review_revisions", "004_wiki_search", "005_evidence_dependencies",
                    "006_project_bilingual_metadata"]
        check("MIG-01", "旧库（001 数据）顺序应用 002→006 迁移", done == expected, (done, expected))
        applied = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
        check("MIG-02", "schema_migrations 记录 001→006 共 6 个版本", applied == ["001_init", *expected], applied)
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
        required = {"knowledge_nodes", "knowledge_edges", "knowledge_anchors", "wiki_pages", "wiki_revisions",
                    "wiki_links", "reader_notes", "reading_state", "knowledge_jobs", "knowledge_proposals",
                    "graph_views", "review_revisions", "wiki_search_index", "wiki_evidence_dependencies"}
        check("MIG-03", "迁移后新增的知识图谱/Wiki/修订/依赖表全部存在", required <= tables, sorted(required - tables))
        after = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in before}
        check("MIG-04", "迁移保留原有用户/项目/文献/分块/问答/证据/引用/反馈数据",
              before == after and before["documents"] == 1 and before["citations"] == 1, (before, after))
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        check("MIG-05", "迁移后外键检查无违规且完整性检查 ok", len(fk) == 0 and integrity == "ok", (len(fk), integrity))
        check("MIG-06", "重复执行 migrate 幂等（不再应用任何脚本）", appdb.migrate(conn) == [], "second migrate not empty")

        kg.sync_project(conn, 1)
        conn.commit()
        nodes = conn.execute("SELECT COUNT(*) FROM knowledge_nodes WHERE project_id=1").fetchone()[0]
        wiki = conn.execute("SELECT COUNT(*) FROM wiki_pages WHERE project_id=1").fetchone()[0]
        check("MIG-07", "迁移后的旧项目可执行知识同步并生成论文节点与 Wiki 页", nodes >= 1 and wiki >= 1, (nodes, wiki))
        conn.close()

        fresh = tmp / "fresh.sqlite3"
        conn2 = sqlite3.connect(fresh, timeout=30)
        conn2.execute("PRAGMA foreign_keys = ON")
        fresh_done = appdb.migrate(conn2)
        conn2.commit()
        check("MIG-08", "空库全量初始化依次应用 001→006",
              fresh_done == ["001_init", *expected], fresh_done)
        conn2.close()
    finally:
        if old_data_dir is None:
            os.environ.pop("DATA_DIR", None)
        else:
            os.environ["DATA_DIR"] = old_data_dir
        if old_db_path is None:
            os.environ.pop("DB_PATH", None)
        else:
            os.environ["DB_PATH"] = old_db_path


def backup_checks(tmp: Path, live_db: Path):
    if not live_db.is_file():
        check("BKP-01", "在线备份正在运行的数据库", False, f"missing live db {live_db}")
        return
    backup = tmp / "backup.sqlite3"
    src = sqlite3.connect(f"file:{live_db}?mode=ro", uri=True, timeout=30)
    dst = sqlite3.connect(backup)
    src.backup(dst)
    src.close()
    integrity = dst.execute("PRAGMA integrity_check").fetchone()[0]
    fk = dst.execute("PRAGMA foreign_key_check").fetchall()
    counts = {t: dst.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("users", "projects", "documents", "pages", "chunks", "knowledge_nodes", "wiki_pages")}
    versions = [r[0] for r in dst.execute("SELECT version FROM schema_migrations ORDER BY version")]
    check("BKP-01", "运行中 SQLite 在线备份成功且 integrity_check=ok、外键无违规",
          integrity == "ok" and len(fk) == 0 and counts["projects"] >= 1 and counts["documents"] >= 14,
          (integrity, len(fk), counts))
    check("BKP-02", "备份包含全部 6 个迁移版本与演示数据", len(versions) == 6 and counts["pages"] >= 219, (versions, counts))
    dst.close()

    restored = tmp / "restored.sqlite3"
    shutil.copy2(backup, restored)
    conn = sqlite3.connect(restored)
    integrity2 = conn.execute("PRAGMA integrity_check").fetchone()[0]
    counts2 = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in counts}
    titles = [r[0] for r in conn.execute("SELECT title FROM documents WHERE deleted_at IS NULL ORDER BY id LIMIT 3")]
    conn.close()
    check("BKP-03", "备份副本可恢复打开且表计数一致、文献可读",
          integrity2 == "ok" and counts2 == counts and len(titles) >= 1, (integrity2, counts2 == counts, titles))


def perf_checks(c, tmp: Path):
    demo = c.get("/auth/demo").json()
    login = c.post("/auth/login", json={"email": demo["email"], "password": demo["password"]}).json()
    dh = {"Authorization": "Bearer " + login["token"]}
    projects = c.get("/projects", headers=dh).json()
    demo_p = next((p for p in projects if "检索增强生成" in p.get("name", "")), None) or next((p for p in projects if p.get("indexed", 0) >= 10), projects[0])
    pid = demo_p["id"]
    P = f"/projects/{pid}"

    mix = [
        ("GET", "/projects", None),
        ("GET", f"{P}/documents", None),
        ("GET", f"{P}/graph?limit=300", None),
        ("GET", f"{P}/knowledge/status", None),
        ("POST", f"{P}/search", {"query": "dense retrieval dual encoder", "method": "bm25", "k": 10}),
        ("POST", f"{P}/search", {"query": "dense retrieval dual encoder", "method": "dynamic", "k": 10}),
        ("POST", f"{P}/search", {"query": "dense retrieval dual encoder", "method": "evidence", "k": 5, "query_mode": "rules"}),
    ]
    jobs = [mix[i % len(mix)] for i in range(60)]

    def one(job):
        method, path, body = job
        t0 = time.perf_counter()
        try:
            r = c.request(method, path, json=body, headers=dh)
            return r.status_code, (time.perf_counter() - t0) * 1000
        except Exception as e:
            return 0, (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
        out = list(ex.map(one, jobs))
    wall = time.perf_counter() - t0
    lat = sorted(x[1] for x in out)
    errors = [x[0] for x in out if x[0] != 200]
    p50 = lat[len(lat) // 2]
    p95 = lat[int(len(lat) * 0.95) - 1]
    check("CONC-01", "并发只读/检索压测：10 线程 60 请求全部 200",
          len(out) == 60 and len(errors) == 0, {"non200": len(errors), "sample": errors[:5]})
    check("CONC-02", "并发压测延迟 p95 在可接受范围（< 5s）", p95 < 5000, {"p50_ms": round(p50, 1), "p95_ms": round(p95, 1)})
    results.append({"id": "INFO-CONC", "desc": "并发压测统计", "status": "INFO",
                    "detail": f"requests=60 workers=10 wall={wall:.2f}s p50={p50:.1f}ms p95={p95:.1f}ms max={lat[-1]:.1f}ms"})
    print(f"INFO-CONC requests=60 workers=10 wall={wall:.2f}s p50={p50:.1f}ms p95={p95:.1f}ms max={lat[-1]:.1f}ms")

    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    reg = c.post("/auth/register", json={"username": f"ops_{rnd}", "email": f"ops_{rnd}@example.test", "password": "password123"}).json()
    uh = {"Authorization": "Bearer " + reg["token"]}
    created = []

    def create_project(i):
        r = c.post("/projects", json={"name": f"并发项目 {rnd} {i}"}, headers=uh)
        return r.status_code, (r.json().get("id") if r.status_code in (200, 201) else None)

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        created = list(ex.map(create_project, range(6)))
    ok_ids = [pid2 for st, pid2 in created if st in (200, 201) and pid2]
    check("CONC-03", "并发写入：6 线程同时创建项目全部成功且 ID 唯一",
          len(ok_ids) == 6 and len(set(ok_ids)) == 6, created)

    if ok_ids:
        tp = ok_ids[0]
        md = "# Concurrency note\n\n## Abstract\n\nDense retrieval encodes queries and passages with dual encoders. " + "Retrieval augmented generation improves factual accuracy. " * 8
        c.post(f"/projects/{tp}/documents", files=[("files", ("conc.md", md.encode(), "text/markdown"))], headers=uh)
        deadline = time.time() + 60
        docs = []
        while time.time() < deadline:
            docs = c.get(f"/projects/{tp}/documents", headers=uh).json()
            if docs and all(d["status"] in ("indexed", "failed") for d in docs):
                break
            time.sleep(0.5)
        qs = ["What does dense retrieval encode?", "How does retrieval augmented generation help?",
              "What are passages encoded with?", "Why does RAG improve accuracy?"]

        def ask(q):
            r = c.post(f"/projects/{tp}/answers", json={"question": q}, headers=uh)
            j = r.json() if r.status_code == 200 else {}
            return r.status_code, j.get("status"), all(x.get("verified") for x in j.get("citations", []))

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            ans = list(ex.map(ask, qs))
        check("CONC-04", "并发写入：同一项目 4 线程同时提问全部返回并保留有效引用",
              all(st == 200 and s in ("answered", "insufficient_evidence") and v for st, s, v in ans), ans)

        # ---------------- large document indexing performance ----------------
        sections = []
        for i in range(400):
            sections.append(f"## Section {i}\n\n"
                            f"Paragraph {i} explains dense retrieval training with positive and hard negative passages. "
                            f"Experiment number {i} evaluates recall on open domain question answering with dual encoders. "
                            f"Retrieval augmented generation combines sparse search and neural ranking for section {i}.\n")
        large = "# Large Performance Document\n\n" + "\n".join(sections)
        t0 = time.perf_counter()
        r = c.post(f"/projects/{tp}/documents", files=[("files", ("large-perf.md", large.encode(), "text/markdown"))], headers=uh)
        upload_ms = (time.perf_counter() - t0) * 1000
        deadline = time.time() + 120
        large_doc = None
        while time.time() < deadline:
            docs = c.get(f"/projects/{tp}/documents", headers=uh).json()
            large_doc = next((d for d in docs if d["file_name"] == "large-perf.md"), None)
            if large_doc and large_doc["status"] in ("indexed", "failed"):
                break
            time.sleep(0.3)
        index_s = time.perf_counter() - t0
        large_ok = large_doc is not None and large_doc["status"] == "indexed"
        check("PERF-01", "大文档（约 400 节 Markdown）上传并完成索引",
              large_ok and large_doc.get("chunks", 0) >= 100,
              (r.status_code, large_doc and large_doc.get("status"), large_doc and large_doc.get("chunks"), round(index_s, 2)))
        if large_ok:
            lt = []
            for _ in range(3):
                t0 = time.perf_counter()
                rs = c.post(f"/projects/{tp}/search", json={"query": "dense retrieval hard negative passages", "method": "dynamic", "k": 10}, headers=uh)
                lt.append((time.perf_counter() - t0) * 1000)
            results.append({"id": "INFO-PERF", "desc": "大文档索引与检索耗时", "status": "INFO",
                            "detail": f"size={len(large)} bytes upload={upload_ms:.0f}ms index_total={index_s:.2f}s chunks={large_doc.get('chunks')} pages={large_doc.get('pages')} dynamic_search_ms={[round(x,1) for x in lt]}"})
            print(f"INFO-PERF size={len(large)} bytes index_total={index_s:.2f}s chunks={large_doc.get('chunks')} pages={large_doc.get('pages')} dynamic_ms={[round(x,1) for x in lt]}")
            check("PERF-02", "大文档项目检索延迟 < 3s", rs.status_code == 200 and statistics.mean(lt) < 3000,
                  (rs.status_code, round(statistics.mean(lt), 1)))

    for pid2 in ok_ids:
        c.delete(f"/projects/{pid2}", headers=uh)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--live-db", default=str(ROOT / "data" / "dev_v2" / "app.sqlite3"))
    args = parser.parse_args()
    global BASE
    BASE = args.base.rstrip("/") + "/api/v1"
    tmp = Path(tempfile.mkdtemp(prefix="paperscope-ops-"))
    try:
        migration_checks(tmp)
        backup_checks(tmp, Path(args.live_db))
        c = httpx.Client(base_url=BASE, timeout=180)
        perf_checks(c, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for x in results if x["status"] == "PASS")
    total = sum(1 for x in results if x["status"] != "INFO")
    print(f"\nTOTAL {total} PASS {passed} FAIL {total - passed}")
    RESULTS_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
