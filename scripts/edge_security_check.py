"""Boundary, permission-matrix and security functional checks for PaperScope.

    python scripts/edge_security_check.py [--base http://127.0.0.1:8011]

Covers EDGE (empty state / limits / formats / failure states / conflicts),
PERM (editor, admin, viewer, outsider matrix) and SEC (injection, XSS storage,
headers, error leakage, IDOR).
"""
import argparse
import io
import json
import random
import string
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8011/api/v1"
RESULTS_FILE = Path(__file__).with_name("edge_security_results.json")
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


def wait_docs(c, pid, h, names=None, timeout=120):
    deadline = time.time() + timeout
    docs = []
    while time.time() < deadline:
        docs = c.get(f"{BASE}/projects/{pid}/documents", headers=h).json()
        targets = [d for d in docs if names is None or d["file_name"] in names]
        if targets and all(d["status"] in ("indexed", "failed") for d in targets):
            return docs
        time.sleep(0.5)
    return docs


DOCS = {
    "dense.md": """# Dense retrieval with dual encoders

Published 2020.

## Abstract

Dense retrieval encodes questions and passages with two separate BERT encoders and ranks passages by the inner
product of their embeddings. Our dual encoder outperforms BM25 lexical matching by a large margin on open-domain
question answering benchmarks. Training uses in-batch negatives, which makes every other passage in the batch a
negative example for the question.

## Conclusion

We show that a dual encoder trained on question and passage pairs is an effective retriever for open-domain
question answering. Future work should study how dual encoders transfer to new domains without labeled data.
""",
    "sparse.md": """# Revisiting lexical BM25 baselines

Published 2021.

## Abstract

Lexical BM25 matching remains a strong baseline for passage retrieval. In zero-shot settings on out-of-domain
collections, BM25 often outperforms dense retrievers that were trained on a single dataset. Dense retrievers fail
to generalize when the vocabulary of the target domain differs from the training data.

## Conclusion

We find that BM25 is robust across domains, although dense retrievers can be better in-domain.
""",
    "rag.md": """# Retrieval augmented generation for language models

Published 2023.

## Abstract

Retrieval augmented generation prepends retrieved documents to the input of a language model. Adding retrieved
documents improves factual accuracy on knowledge intensive tasks. However, adding too many documents can degrade
performance because the language model struggles to use information in the middle of long contexts.

## Limitations

Our study is limited to English Wikipedia; future work should evaluate other corpora and languages.
""",
    "context.md": """# How language models use long contexts

Published 2024.

## Abstract

Language models do not robustly use information in long input contexts. Performance degrades when relevant
documents are placed in the middle of the context, and adding more retrieved documents does not always improve
accuracy. Retrieval augmented generation therefore needs careful selection of a few relevant passages.

## Conclusion

We show that position of evidence matters and leave better context selection to future research.
""",
}


def make_docx():
    from docx import Document
    d = Document()
    d.add_heading("Engineering report on sparse retrieval", level=1)
    d.add_paragraph("Sparse retrieval with BM25 ranks documents by term statistics and remains robust across domains. "
                    "Our evaluation shows recall improvements on out-of-domain collections.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def make_pptx():
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(2))
    box.text_frame.text = "Retrieval augmented generation systems combine a retriever with a language model to improve factual accuracy."
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def make_blank_pdf():
    from pypdf import PdfWriter
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def main():
    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    c = httpx.Client(base_url=BASE, timeout=180)

    def reg(name):
        r = c.post("/auth/register", json={"username": f"{name}_{rnd}", "email": f"{name}_{rnd}@example.test", "password": "password123"})
        assert r.status_code == 201, r.text
        return {"Authorization": "Bearer " + r.json()["token"]}, f"{name}_{rnd}@example.test"

    owner, _ = reg("owner")
    editor, editor_email = reg("editor")
    viewer, viewer_email = reg("viewer")
    outsider, _ = reg("outsider")
    demo_token = c.post("/auth/login", json=c.get("/auth/demo").json()).json()["token"]
    admin = {"Authorization": "Bearer " + demo_token}

    # ---------------- EDGE: empty project ----------------
    E = c.post("/projects", json={"name": f"EDGE 空项目 {rnd}"}, headers=owner).json()["id"]
    PE = f"/projects/{E}"
    r = c.post(f"{PE}/search", json={"query": "dense retrieval"}, headers=owner)
    check("EDGE-01", "空项目检索返回 200 且结果为空", r.status_code == 200 and r.json().get("results") == [], (r.status_code, r.text[:120]))
    r = c.post(f"{PE}/answers", json={"question": "What is dense retrieval?"}, headers=owner)
    check("EDGE-02", "空项目问答返回 insufficient_evidence", r.status_code == 200 and r.json().get("status") == "insufficient_evidence"
          and not r.json().get("citations"), (r.status_code, r.json().get("status")))
    r1 = c.post(f"{PE}/reviews", json={"k": 2}, headers=owner)
    r2 = c.get(f"{PE}/trends", headers=owner)
    check("EDGE-03", "空项目综述/趋势返回 422 insufficient_documents",
          r1.status_code == 422 and code(r1) == "insufficient_documents" and r2.status_code == 422, (r1.status_code, code(r1), r2.status_code))
    g = c.get(f"{PE}/graph", headers=owner)
    ins = c.get(f"{PE}/knowledge/insights", headers=owner)
    stt = c.get(f"{PE}/knowledge/status", headers=owner)
    check("EDGE-04", "空项目图谱/洞察/状态返回空结构 200",
          g.status_code == 200 and g.json()["nodes"] == [] and g.json()["edges"] == []
          and ins.status_code == 200 and ins.json()["yearly"] == [] and stt.status_code == 200 and stt.json()["nodes"] == 0,
          (g.status_code, ins.status_code, stt.status_code))
    wl = c.get(f"{PE}/wiki/pages", headers=owner)
    we = c.get(f"{PE}/wiki/export", headers=owner)
    lint = c.get(f"{PE}/wiki/lint", headers=owner)
    check("EDGE-05", "空项目 Wiki 列表/导出/一致性检查正常",
          wl.status_code == 200 and wl.json() == [] and we.status_code == 200 and we.content[:2] == b"PK"
          and lint.status_code == 200 and lint.json() == {"unresolved_links": [], "isolated_pages": []},
          (wl.status_code, we.status_code, lint.status_code))

    # ---------------- EDGE: input limits ----------------
    P = c.post("/projects", json={"name": f"EDGE 主项目 {rnd}"}, headers=owner).json()["id"]
    PP = f"/projects/{P}"
    c.post(f"{PP}/members", json={"email": editor_email, "role": "editor"}, headers=owner)
    c.post(f"{PP}/members", json={"email": viewer_email, "role": "viewer"}, headers=owner)
    r = c.post("/projects", json={"name": "x" * 81}, headers=owner)
    check("EDGE-06", "项目名超过 80 字符返回 422", r.status_code == 422, r.status_code)

    files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
    c.post(f"{PP}/documents", files=files, headers=owner)
    docs = wait_docs(c, P, owner)
    by_name = {d["file_name"]: d for d in docs}
    dense_id = by_name["dense.md"]["id"]
    r = c.patch(f"{PP}/documents/{dense_id}", json={"title": "x" * 301}, headers=owner)
    check("EDGE-07", "文献标题超过 300 字符返回 422", r.status_code == 422, r.status_code)
    r1 = c.post(f"{PP}/comparisons", json={"claim": "hi", "document_ids": [dense_id, by_name["sparse.md"]["id"]]}, headers=owner)
    r2 = c.post(f"{PP}/comparisons", json={"claim": "x" * 501, "document_ids": [dense_id, by_name["sparse.md"]["id"]]}, headers=owner)
    check("EDGE-08", "主张过短(<5)/过长(>500) 返回 422", r1.status_code == 422 and r2.status_code == 422, (r1.status_code, r2.status_code))
    r = c.patch(f"{PP}/documents/{dense_id}", json={"tags": [f"t{i}" for i in range(21)]}, headers=owner)
    check("EDGE-09", "文献标签超过 20 个返回 422", r.status_code == 422, r.status_code)
    many = [("files", (f"m{i}.md", f"# Doc {i}\n\nUnique content {i} {rnd}.".encode(), "text/markdown")) for i in range(31)]
    r = c.post(f"{PP}/documents", files=many, headers=owner)
    check("EDGE-10", "单次上传超过 30 个文件返回 413", r.status_code == 413 and code(r) == "too_many_files", (r.status_code, code(r)))
    big = b"a" * (26 * 1024 * 1024)
    r = c.post(f"{PP}/documents", files=[("files", ("big.md", big, "text/markdown"))], headers=owner)
    check("EDGE-11", "上传超过 25MB 文件返回 413", r.status_code == 413 and code(r) == "file_too_large", (r.status_code, code(r)))

    # ---------------- EDGE: extra formats & failure states ----------------
    html = b"<html><body><h1>HTML retrieval notes</h1><p>Sparse retrieval with BM25 is robust on out-of-domain collections.</p></body></html>"
    txt = b"Plain text notes\n\nRetrieval augmented generation improves factual accuracy on knowledge intensive tasks.\n\nSecond section about BM25 ranking."
    c.post(f"{PP}/documents", files=[
        ("files", ("report.docx", make_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
        ("files", ("slides.pptx", make_pptx(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")),
        ("files", ("notes.html", html, "text/html")),
        ("files", ("plain.txt", txt, "text/plain")),
    ], headers=owner)
    docs = wait_docs(c, P, owner, {"report.docx", "slides.pptx", "notes.html", "plain.txt"})
    by_name = {d["file_name"]: d for d in docs}
    for cid, name, unit in [("EDGE-12", "report.docx", "section"), ("EDGE-13", "slides.pptx", "slide"),
                            ("EDGE-14", "notes.html", "section"), ("EDGE-15", "plain.txt", "section")]:
        d = by_name.get(name, {})
        check(cid, f"{name} 导入索引成功（location_unit={unit}）",
              d.get("status") == "indexed" and d.get("location_unit") == unit and d.get("chunks", 0) > 0,
              (d.get("status"), d.get("location_unit"), d.get("error_code")))

    blank_pdf = make_blank_pdf()
    damaged = b"%PDF-1.4\nthis is not a valid pdf body\n"
    blank_md = b"   \n\n   \n"
    c.post(f"{PP}/documents", files=[
        ("files", ("blank.pdf", blank_pdf, "application/pdf")),
        ("files", ("damaged.pdf", damaged, "application/pdf")),
        ("files", ("blank.md", blank_md, "text/markdown")),
    ], headers=owner)
    docs = wait_docs(c, P, owner, {"blank.pdf", "damaged.pdf", "blank.md"})
    bn = {d["file_name"]: d for d in docs}
    check("EDGE-16", "无文本 PDF 索引失败 error_code=no_text",
          bn["blank.pdf"]["status"] == "failed" and bn["blank.pdf"]["error_code"] == "no_text", (bn["blank.pdf"]["status"], bn["blank.pdf"]["error_code"]))
    check("EDGE-17", "损坏 PDF 索引失败并给出明确错误码",
          bn["damaged.pdf"]["status"] == "failed" and bn["damaged.pdf"]["error_code"] in {"invalid_pdf", "parse_failed"},
          (bn["damaged.pdf"]["status"], bn["damaged.pdf"]["error_code"]))
    check("EDGE-29", "空白 Markdown 索引失败 error_code=no_text",
          bn["blank.md"]["status"] == "failed" and bn["blank.md"]["error_code"] == "no_text", (bn["blank.md"]["status"], bn["blank.md"]["error_code"]))

    # ---------------- EDGE: snapshot after deletion ----------------
    snap_md = f"# Snapshot deletion study\n\nPublished 2024.\n\n## Abstract\n\nDense retrieval encodes questions and passages with two separate BERT encoders. Training uses in-batch negatives, which makes every other passage in the batch a negative example for the question. The sentinel token {rnd}snap appears only in this removable document.\n"
    c.post(f"{PP}/documents", files=[("files", ("snapshot.md", snap_md.encode(), "text/markdown"))], headers=owner)
    wait_docs(c, P, owner, {"snapshot.md"})
    snap_doc = next(d for d in c.get(f"{PP}/documents", headers=owner).json() if d["file_name"] == "snapshot.md")
    ans = c.post(f"{PP}/answers", json={"question": "What are in-batch negatives in dual encoder training?",
                                        "document_ids": [snap_doc["id"]]}, headers=owner).json()
    cited = [x for x in ans.get("citations", [])]
    check("EDGE-18a", "删除前问答产生引用（前置）", bool(cited), ans.get("status"))
    if cited:
        ev = cited[0]
        c.delete(f"{PP}/documents/{snap_doc['id']}", headers=owner)
        r = c.get(f"{PP}/evidence/{ev['id']}", headers=owner)
        body = r.json()
        srch = c.post(f"{PP}/search", json={"query": f"{rnd}snap", "method": "bm25"}, headers=owner).json()
        check("EDGE-18", "删除文档后证据快照仍可查且标记不可用/未核验",
              r.status_code == 200 and body.get("document_available") is False and body["verification"]["verified"] is False
              and not any(x["document_id"] == snap_doc["id"] for x in srch.get("results", [])),
              (r.status_code, body.get("document_available"), body.get("verification")))
        r2 = c.delete(f"{PP}/documents/{snap_doc['id']}", headers=owner)
        check("EDGE-30", "重复删除已删除文档返回 404", r2.status_code == 404, r2.status_code)
    else:
        check("EDGE-18", "删除文档后证据快照仍可查且标记不可用/未核验", False, "前置未产生引用")
        check("EDGE-30", "重复删除已删除文档返回 404", False, "前置未产生引用")

    check("EDGE-19", "不存在的文档返回 404", c.get(f"{PP}/documents/999999", headers=owner).status_code == 404, "")
    check("EDGE-20", "不存在的比较记录返回 404", c.get(f"{PP}/comparisons/999999", headers=owner).status_code == 404, "")
    check("EDGE-21", "不存在的综述记录返回 404", c.get(f"{PP}/reviews/999999", headers=owner).status_code == 404, "")
    check("EDGE-22", "不存在的 Wiki 页面返回 404", c.get(f"{PP}/wiki/pages/999999", headers=owner).status_code == 404, "")
    check("EDGE-23", "不存在的索引任务返回 404", c.get(f"{PP}/tasks/999999", headers=owner).status_code == 404, "")

    # two users edit the same Wiki revision
    w = c.post(f"{PP}/wiki/pages", json={"title": "EDGE conflict page", "kind": "topic"}, headers=owner).json()
    r1 = c.patch(f"{PP}/wiki/pages/{w['id']}", json={"title": w["title"], "markdown": "owner edit", "base_revision": w["revision"]}, headers=owner)
    r2 = c.patch(f"{PP}/wiki/pages/{w['id']}", json={"title": w["title"], "markdown": "editor stale edit", "base_revision": w["revision"]}, headers=editor)
    check("EDGE-24", "两用户基于同一 Wiki 修订并发编辑：后提交者 409", r1.status_code == 200 and r2.status_code == 409, (r1.status_code, r2.status_code))
    rev = c.post(f"{PP}/reviews", json={"k": 2}, headers=owner).json()
    r1 = c.put(f"{PP}/reviews/{rev['id']}/draft", json={"draft": "owner draft", "base_revision": 1}, headers=owner)
    r2 = c.put(f"{PP}/reviews/{rev['id']}/draft", json={"draft": "editor stale draft", "base_revision": 1}, headers=editor)
    check("EDGE-25", "两用户基于同一综述修订保存草稿：后提交者 409", r1.status_code == 200 and r2.status_code == 409, (r1.status_code, r2.status_code))
    r = c.post(f"{PP}/reader/{dense_id}/notes", json={"body": "x" * 20001}, headers=owner)
    check("EDGE-26", "笔记正文超过 20000 字符返回 422", r.status_code == 422, r.status_code)
    r = c.get("/auth/me", headers={"Authorization": "Bearer definitely-not-a-real-token"})
    check("EDGE-27", "伪造 token 访问返回 401", r.status_code == 401, r.status_code)
    r = c.patch(f"{PP}/documents/{dense_id}", json={"tags": ["检索增强", "🚀 向量"]}, headers=owner)
    check("EDGE-28", "中文/emoji 标签保存并原样返回", r.status_code == 200 and {"检索增强", "🚀 向量"} <= set(r.json().get("tags", [])), r.text[:150])

    # ---------------- PERM: editor / admin / viewer / outsider ----------------
    ed_md = b"# Editor uploaded paper\n\nPublished 2022.\n\n## Abstract\n\nEditor uploaded content about dense retrieval and passage ranking.\n"
    r = c.post(f"{PP}/documents", files=[("files", ("editor_doc.md", ed_md, "text/markdown"))], headers=editor)
    check("PERM-01", "editor 成员可上传文档", r.status_code == 202, (r.status_code, r.text[:120]))
    wait_docs(c, P, owner, {"editor_doc.md"})
    ans_ed = c.post(f"{PP}/answers", json={"question": "What are in-batch negatives in dual encoder training?"}, headers=editor).json()
    check("PERM-02", "editor 成员可提问并得到回答", ans_ed.get("status") in {"answered", "insufficient_evidence"}, ans_ed.get("status"))
    r = c.post(f"{PP}/comparisons", json={"claim": "Dense retrievers outperform BM25 for passage retrieval.",
                                          "document_ids": [dense_id, by_name["sparse.md"]["id"]]}, headers=editor)
    check("PERM-03", "editor 成员可发起观点比较", r.status_code == 200, r.status_code)
    r = c.post(f"{PP}/reviews", json={"k": 2}, headers=editor)
    check("PERM-04", "editor 成员可生成综述", r.status_code == 200, r.status_code)
    wp = c.post(f"{PP}/wiki/pages", json={"title": "Editor wiki page", "kind": "method"}, headers=editor)
    r = c.patch(f"{PP}/wiki/pages/{wp.json()['id']}", json={"title": "Editor wiki page", "markdown": "editor content", "base_revision": 1}, headers=editor) if wp.status_code == 201 else wp
    check("PERM-05", "editor 成员可创建并编辑 Wiki", wp.status_code == 201 and r.status_code == 200, (wp.status_code, r.status_code))
    r = c.patch(f"{PP}", json={"description": "editor try"}, headers=editor)
    check("PERM-06", "editor 成员不能修改项目设置 403", r.status_code == 403, r.status_code)
    r = c.delete(f"{PP}", headers=editor)
    check("PERM-07", "editor 成员不能删除项目 403", r.status_code == 403, r.status_code)
    r = c.post(f"{PP}/members", json={"email": viewer_email, "role": "viewer"}, headers=editor)
    check("PERM-08", "editor 成员不能添加成员 403", r.status_code == 403, r.status_code)
    c.post(f"{PP}/members", json={"email": viewer_email, "role": "editor"}, headers=owner)
    detail = c.get(PP, headers=viewer).json()
    role_now = next((m["role"] for m in detail["members"] if m["email"] == viewer_email), None)
    up = c.post(f"{PP}/documents", files=[("files", ("viewer_promoted.md", b"# Promoted editor paper\n\nPublished 2022.\n\n## Abstract\n\nPromoted editor upload about retrieval.\n", "text/markdown"))], headers=viewer)
    check("PERM-09", "成员角色变更 viewer→editor 后权限生效", role_now == "editor" and up.status_code == 202, (role_now, up.status_code))
    r = c.get(PP, headers=admin)
    check("PERM-10", "admin 账号可访问非成员项目", r.status_code == 200 and r.json().get("my_role") == "owner", (r.status_code, r.json().get("my_role") if r.status_code == 200 else r.text[:120]))
    c.post(f"{PP}/members", json={"email": viewer_email, "role": "viewer"}, headers=owner)
    raw = c.get(f"{PP}/documents/{dense_id}/pages/1", headers=owner).json()["text"]
    note = c.post(f"{PP}/reader/{dense_id}/notes", json={"body": "viewer personal note",
                                                         "anchor": {"document_id": dense_id, "page": 1, "char_start": 0, "char_end": min(40, len(raw)), "excerpt": raw[:40]}}, headers=viewer)
    rd = c.get(f"{PP}/reader/{dense_id}", headers=viewer).json()
    check("PERM-11", "viewer 可在阅读器创建个人笔记", note.status_code == 201 and any(n["body"] == "viewer personal note" for n in rd.get("notes", [])), note.status_code)
    r = c.delete(f"{PP}/documents/{dense_id}", headers=viewer)
    check("PERM-12", "viewer 不能删除文档 403", r.status_code == 403, r.status_code)
    r = c.patch(f"{PP}/wiki/pages/{w['id']}", json={"title": w["title"], "markdown": "viewer edit", "base_revision": 2}, headers=viewer)
    check("PERM-13", "viewer 不能编辑已有 Wiki 页面 403", r.status_code == 403, r.status_code)
    r1 = c.get(f"{PP}/documents/{dense_id}", headers=outsider)
    r2 = c.get(f"{PP}/documents/{dense_id}/pages/1", headers=outsider)
    r3 = c.get(f"{PP}/documents/{dense_id}/file", headers=outsider)
    check("PERM-14", "非成员不能读取文档详情/原页/原文件 404", r1.status_code == r2.status_code == r3.status_code == 404, (r1.status_code, r2.status_code, r3.status_code))
    r = c.post(f"{PP}/reader/{dense_id}/notes", json={"body": "outsider note"}, headers=outsider)
    check("PERM-15", "非成员不能创建笔记 404", r.status_code == 404, r.status_code)

    # ---------------- SEC ----------------
    r = c.post("/auth/login", json={"email": "' OR '1'='1", "password": "whatever"})
    check("SEC-01", "SQL 注入式登录返回 401", r.status_code == 401, (r.status_code, r.text[:120]))
    sqli = "' OR 1=1 -- "
    r = c.post(f"{PP}/search", json={"query": sqli, "method": "bm25", "k": 10}, headers=owner)
    ok_ids = r.status_code == 200 and {x["document_id"] for x in r.json().get("results", [])} <= {d["id"] for d in c.get(f"{PP}/documents", headers=owner).json()}
    check("SEC-02", "检索 SQL 注入字符串不死 500 且不越权返回数据", ok_ids, (r.status_code, r.text[:120]))
    r1 = c.get(f"{PP}/wiki/pages", params={"q": sqli}, headers=owner)
    r2 = c.post(f"{PP}/search", json={"query": sqli, "method": "wiki"}, headers=owner)
    check("SEC-03", "Wiki 列表/检索 SQL 注入字符串正常处理", r1.status_code == 200 and r2.status_code == 200, (r1.status_code, r2.status_code))
    xss = "<script>alert(1)</script> <img src=x onerror=alert(1)>"
    wx = c.post(f"{PP}/wiki/pages", json={"title": "XSS probe", "kind": "topic"}, headers=owner).json()
    c.patch(f"{PP}/wiki/pages/{wx['id']}", json={"title": "XSS probe", "markdown": xss, "base_revision": 1}, headers=owner)
    got = c.get(f"{PP}/wiki/pages/{wx['id']}", headers=owner).json()
    check("SEC-04", "XSS 载荷仅作为文本存储，不被服务端解释或剥离",
          got.get("markdown") == xss and got.get("revision") == 2, got.get("markdown"))
    html_id = by_name["notes.html"]["id"]
    fh = c.get(f"{PP}/documents/{html_id}/file", headers=owner)
    check("SEC-05", "上传 HTML 文件响应带 CSP sandbox 与 nosniff 头",
          fh.status_code == 200 and "sandbox" in fh.headers.get("content-security-policy", "")
          and fh.headers.get("x-content-type-options") == "nosniff",
          dict(fh.headers))
    logs = []
    for req in (c.get(f"{PP}/documents/999999", headers=owner), c.post(f"{PP}/search", json={"query": "a"}, headers=owner),
                c.post(f"{PP}/documents", files=[("files", ("run.exe", b"MZ", "application/octet-stream"))], headers=owner)):
        body = req.text.lower()
        logs.append(not any(s in body for s in ("traceback", "sqlite3", "/users/", ".py")))
    check("SEC-06", "错误响应不泄露堆栈/文件路径/数据库细节", all(logs), logs)
    r = c.post("/projects", content=b"{not valid json", headers={**owner, "Content-Type": "application/json"})
    check("SEC-07", "畸形 JSON 请求体返回 4xx 而非 500", 400 <= r.status_code < 500, (r.status_code, r.text[:120]))
    r = c.post(f"{PP}/search", json={"query": "x" * 501}, headers=owner)
    check("SEC-08", "超长查询字符串(>500)返回 422", r.status_code == 422, r.status_code)
    r1 = c.get(f"{PP}/documents/{dense_id}/file")
    r2 = c.get(f"{PP}/wiki/export")
    check("SEC-09", "未认证访问下载/导出端点返回 401", r1.status_code == 401 and r2.status_code == 401, (r1.status_code, r2.status_code))
    O = c.post("/projects", json={"name": f"SEC outsider own {rnd}"}, headers=outsider).json()["id"]
    ed_msg_id = ans_ed.get("message_id")
    ed_ev_id = ans_ed["citations"][0]["id"] if ans_ed.get("citations") else None
    check("SEC-10a", "前置：editor 回答产生 message/evidence", bool(ed_msg_id and ed_ev_id), (ed_msg_id, ed_ev_id))
    idor_ok = True
    if ed_msg_id:
        idor_ok &= c.get(f"/projects/{O}/answers/{ed_msg_id}", headers=outsider).status_code == 404
    if ed_ev_id:
        idor_ok &= c.get(f"/projects/{O}/evidence/{ed_ev_id}", headers=outsider).status_code == 404
    check("SEC-10", "跨项目 IDOR：用自己项目路径访问他人项目回答/证据返回 404", idor_ok, (ed_msg_id, ed_ev_id))
    r = c.get(f"/projects/{O}/wiki/pages/{w['id']}", headers=outsider)
    check("SEC-11", "跨项目 IDOR：Wiki 页面 ID 不可跨项目访问 404", r.status_code == 404, r.status_code)

    # cleanup
    c.delete(PP, headers=owner)
    c.delete(PE, headers=owner)
    c.delete(f"/projects/{O}", headers=outsider)

    passed = sum(1 for x in results if x["status"] == "PASS")
    failed = [x for x in results if x["status"] == "FAIL"]
    print(f"\nTOTAL {len(results)} PASS {passed} FAIL {len(failed)}")
    for f in failed:
        print("  FAILED:", f["id"], f["desc"], f["detail"][:200])
    with open(RESULTS_FILE, "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    args = parser.parse_args()
    BASE = args.base.rstrip("/") + "/api/v1"
    main()
