"""API-level functional verification for PaperScope (run against a live server).

    python scripts/functional_check.py [--base http://127.0.0.1:8011]
"""
import argparse
import io
import json
import random
import string
import time
import zipfile
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8011/api/v1"
ROOT = str(Path(__file__).resolve().parents[1])
RESULTS_FILE = Path(__file__).with_name("functional_check_results.json")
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


def wait_docs(c, pid, headers, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        docs = c.get(f"{BASE}/projects/{pid}/documents", headers=headers).json()
        if docs and all(d["status"] in ("indexed", "failed") for d in docs):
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


def main():
    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    c = httpx.Client(base_url=BASE, timeout=180)
    main_h = {}
    viewer_h = {}
    outsider_h = {}

    # ---------------- AUTH ----------------
    email = f"tester_{rnd}@example.test"
    r = c.post("/auth/register", json={"username": f"tester_{rnd}", "email": email, "password": "password123"})
    check("AUTH-01", "注册新账号成功", r.status_code == 201 and "token" in r.json(), r.text[:200])
    main_h = {"Authorization": "Bearer " + r.json()["token"]}
    llm_on = c.get("/system", headers=main_h).json().get("engines", {}).get("llm", False)
    r = c.post("/auth/register", json={"username": f"tester2_{rnd}", "email": email, "password": "password123"})
    check("AUTH-02", "重复邮箱注册拒绝", r.status_code == 409, r.status_code)
    r = c.post("/auth/register", json={"username": f"short_{rnd}", "email": f"short_{rnd}@example.test", "password": "123"})
    check("AUTH-03", "弱密码(<8位)被拒绝", r.status_code == 422, r.status_code)
    r = c.post("/auth/register", json={"username": f"badmail_{rnd}", "email": "not-an-email", "password": "password123"})
    check("AUTH-04", "非法邮箱被拒绝", r.status_code == 422 and code(r) == "invalid_email", r.text[:200])
    r = c.post("/auth/login", json={"email": email, "password": "password123"})
    check("AUTH-05", "正确账号密码登录成功", r.status_code == 200 and r.json()["user"]["email"] == email, r.status_code)
    r = c.post("/auth/login", json={"email": email, "password": "wrong-password"})
    check("AUTH-06", "错误密码登录失败", r.status_code == 401 and code(r) == "invalid_credentials", r.text[:200])
    r = c.get("/auth/me")
    check("AUTH-07", "未带 token 访问 /auth/me 返回 401", r.status_code == 401, r.status_code)
    r = c.post("/auth/register", json={"username": f"tmp_{rnd}", "email": f"tmp_{rnd}@example.test", "password": "password123"})
    tmp_h = {"Authorization": "Bearer " + r.json()["token"]}
    r = c.post("/auth/logout", headers=tmp_h)
    me = c.get("/auth/me", headers=tmp_h)
    check("AUTH-08", "登出后 token 失效", r.status_code == 200 and me.status_code == 401, (r.status_code, me.status_code))
    r = c.get("/auth/demo")
    check("AUTH-09", "演示账号信息接口可用", r.status_code == 200 and r.json().get("email") == "demo@example.com", r.text[:120])

    # 其他用户
    r = c.post("/auth/register", json={"username": f"viewer_{rnd}", "email": f"viewer_{rnd}@example.test", "password": "password123"})
    viewer_email = f"viewer_{rnd}@example.test"
    viewer_h = {"Authorization": "Bearer " + r.json()["token"]}
    r = c.post("/auth/register", json={"username": f"outsider_{rnd}", "email": f"outsider_{rnd}@example.test", "password": "password123"})
    outsider_h = {"Authorization": "Bearer " + r.json()["token"]}

    # ---------------- PROJECT ----------------
    r = c.post("/projects", json={"name": f"TC 功能测试 {rnd}", "description": "自动化功能验证"}, headers=main_h)
    check("PROJ-01", "创建项目成功", r.status_code == 201 and r.json()["id"], r.text[:200])
    pid = r.json()["id"]
    P = f"/projects/{pid}"
    r = c.post("/projects", json={"name": ""}, headers=main_h)
    check("PROJ-02", "空项目名被拒绝", r.status_code == 422, r.status_code)
    r = c.get("/projects", headers=main_h)
    check("PROJ-03", "项目列表包含新建项目", any(p["id"] == pid for p in r.json()), r.status_code)
    r = c.get(P, headers=main_h)
    check("PROJ-04", "项目详情含成员列表", r.status_code == 200 and any(m["role"] == "owner" for m in r.json()["members"]), r.text[:200])
    r = c.patch(P, json={"description": "已更新描述"}, headers=main_h)
    check("PROJ-05", "修改项目描述成功", r.status_code == 200 and r.json()["description"] == "已更新描述", r.status_code)
    r = c.get(P, headers=outsider_h)
    check("PROJ-06", "非成员访问项目返回 404", r.status_code == 404, r.status_code)
    r = c.get("/projects", headers=outsider_h)
    check("PROJ-07", "非成员项目列表不含该项目", pid not in [p["id"] for p in r.json()], r.status_code)
    r = c.post(f"{P}/members", json={"email": viewer_email, "role": "viewer"}, headers=main_h)
    check("PROJ-08", "添加只读成员成功", r.status_code == 201, r.text[:200])
    r = c.post(f"{P}/members", json={"email": "nobody@example.test", "role": "viewer"}, headers=main_h)
    check("PROJ-09", "添加不存在邮箱成员返回 404", r.status_code == 404, r.status_code)
    r = c.get(P, headers=viewer_h)
    check("PROJ-10", "只读成员可查看项目", r.status_code == 200, r.status_code)
    r = c.patch(P, json={"description": "viewer 改"}, headers=viewer_h)
    check("PROJ-11", "只读成员修改项目被拒 403", r.status_code == 403, r.status_code)
    r = c.delete(P, headers=viewer_h)
    check("PROJ-12", "只读成员删除项目被拒 403", r.status_code == 403, r.status_code)
    r = c.post(f"{P}/search", json={"query": "dense retrieval"}, headers=outsider_h)
    check("PROJ-13", "非成员检索项目返回 404", r.status_code == 404, r.status_code)

    # ---------------- DOCUMENT ----------------
    files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
    r = c.post(f"{P}/documents", files=files, headers=main_h)
    acc = r.json().get("accepted", []) if r.status_code == 202 else []
    task_ids = [a["task_id"] for a in acc]
    check("DOC-01", "批量上传 4 个 Markdown 被接受", r.status_code == 202 and len(acc) == 4, r.text[:200])
    docs = wait_docs(c, pid, main_h)
    check("DOC-02", "上传文档全部索引完成", len(docs) == 4 and all(d["status"] == "indexed" for d in docs),
          [(d["file_name"], d["status"]) for d in docs])
    by_name = {d["file_name"]: d for d in docs}
    dense_id = by_name["dense.md"]["id"]
    sparse_id = by_name["sparse.md"]["id"]
    rag_id = by_name["rag.md"]["id"]
    ctx_id = by_name["context.md"]["id"]
    check("DOC-03", "文档分块数 > 0", all(d["chunks"] > 0 for d in docs), [(d["file_name"], d["chunks"]) for d in docs])
    r = c.get(f"{P}/documents", params={"year": 2020}, headers=main_h)
    check("DOC-04", "按年份筛选文献", len(r.json()) == 1 and r.json()[0]["file_name"] == "dense.md", [d["file_name"] for d in r.json()])
    r = c.get(f"{P}/documents", params={"q": "BM25"}, headers=main_h)
    check("DOC-05", "按关键词筛选文献", any(d["file_name"] == "sparse.md" for d in r.json()), r.status_code)
    r = c.patch(f"{P}/documents/{dense_id}", json={"tags": ["retrieval", "dense"], "year": 2020}, headers=main_h)
    check("DOC-06", "修改文献标签/元数据", r.status_code == 200 and "dense" in r.json()["tags"], r.text[:200])
    r = c.get(f"{P}/documents", params={"tag": "dense"}, headers=main_h)
    check("DOC-07", "按标签筛选文献", [d["id"] for d in r.json()] == [dense_id], r.text[:200])
    r = c.get(f"{P}/documents/{dense_id}", headers=main_h)
    sec_strategies = {s["strategy"] for s in r.json().get("sections", [])}
    check("DOC-08", "文档详情含任务与两种分块策略", r.status_code == 200 and r.json()["tasks"][0]["status"] == "completed"
          and sec_strategies == {"fixed", "structural"}, (sec_strategies, r.status_code))
    r = c.get(f"{P}/tasks/{task_ids[0]}", headers=main_h)
    check("DOC-09", "查询索引任务状态为 completed", r.status_code == 200 and r.json()["status"] == "completed", r.text[:200])

    pdf = open(f"{ROOT}/data/demo_papers/dpr.pdf", "rb").read()
    r = c.post(f"{P}/documents", files=[("files", ("dpr.pdf", pdf, "application/pdf"))], headers=main_h)
    check("DOC-10", "上传 PDF 被接受", r.status_code == 202 and r.json()["accepted"], r.text[:200])
    deadline = time.time() + 120
    pdf_doc = None
    while time.time() < deadline:
        docs = c.get(f"{P}/documents", headers=main_h).json()
        pdf_doc = next((d for d in docs if d["file_name"] == "dpr.pdf"), None)
        if pdf_doc and pdf_doc["status"] in ("indexed", "failed"):
            break
        time.sleep(0.5)
    check("DOC-11", "PDF 索引完成（13 页，按页定位）", pdf_doc and pdf_doc["status"] == "indexed" and pdf_doc["pages"] == 13
          and pdf_doc["location_unit"] == "pdf_page", pdf_doc)
    pdf_id = pdf_doc["id"] if pdf_doc else None

    r = c.post(f"{P}/documents", files=[("files", ("copy.md", DOCS["dense.md"].encode(), "text/markdown"))], headers=main_h)
    check("DOC-12", "重复文件返回 409 duplicate", r.status_code == 409 and code(r) == "duplicate", (r.status_code, code(r)))
    r = c.post(f"{P}/documents", files=[("files", ("run.exe", b"MZ\x90\x00", "application/octet-stream"))], headers=main_h)
    check("DOC-13", "不支持的文件类型返回 415", r.status_code == 415, (r.status_code, code(r)))
    r = c.post(f"{P}/documents", files=[("files", ("fake.pdf", b"not a pdf", "application/pdf"))], headers=main_h)
    check("DOC-14", "伪装 PDF 被签名校验拒绝", r.status_code == 415, (r.status_code, code(r)))
    r = c.post(f"{P}/documents", files=[("files", ("empty.md", b"", "text/markdown"))], headers=main_h)
    check("DOC-15", "空文件被拒绝 400", r.status_code == 400, (r.status_code, code(r)))
    r = c.post(f"{P}/documents", files=[("files", ("../../evil.md", b"# Evil\n\nSome text content for indexing.", "text/markdown"))], headers=main_h)
    evil_id = r.json()["accepted"][0]["document_id"] if r.status_code == 202 and r.json().get("accepted") else None
    evil_name = r.json()["accepted"][0]["file"] if evil_id else ""
    check("DOC-16", "路径穿越文件名被清洗", r.status_code == 202 and "/" not in evil_name and ".." not in evil_name, (r.status_code, evil_name))
    if evil_id:
        wait_docs(c, pid, main_h)
        c.delete(f"{P}/documents/{evil_id}", headers=main_h)

    r = c.get(f"{P}/documents/{pdf_id}/pages/1", headers=main_h)
    check("DOC-17", "读取 PDF 第 1 页文本", r.status_code == 200 and len(r.json()["text"]) > 100, r.status_code)
    r = c.get(f"{P}/documents/{pdf_id}/pages/999", headers=main_h)
    check("DOC-18", "越界页码返回 404", r.status_code == 404, r.status_code)
    r = c.get(f"{P}/documents/{pdf_id}/file", headers=main_h)
    check("DOC-19", "下载原文件成功", r.status_code == 200 and r.content.startswith(b"%PDF"), r.status_code)
    r = c.post(f"{P}/documents/{dense_id}/reindex", headers=main_h)
    check("DOC-20", "重建索引返回 202 任务号", r.status_code == 202 and r.json().get("task_id"), r.text[:200])
    deadline = time.time() + 60
    re_ok = False
    while time.time() < deadline:
        d = c.get(f"{P}/documents/{dense_id}", headers=main_h).json()
        if d["status"] == "indexed":
            re_ok = True
            break
        time.sleep(0.5)
    check("DOC-21", "重建索引后恢复 indexed", re_ok, d.get("status"))

    # 删除文档后不可检索
    extra = b"# Deletion sentinel study\n\nPublished 2024.\n\n## Abstract\n\nThe sentinel token zyxdeletionmarker appears only here in this paper about removable documents.\n"
    r = c.post(f"{P}/documents", files=[("files", ("extra.md", extra, "text/markdown"))], headers=main_h)
    extra_id = r.json()["accepted"][0]["document_id"]
    wait_docs(c, pid, main_h)
    hit_before = c.post(f"{P}/search", json={"query": "zyxdeletionmarker", "method": "bm25"}, headers=main_h).json()["results"]
    c.delete(f"{P}/documents/{extra_id}", headers=main_h)
    hit_after = c.post(f"{P}/search", json={"query": "zyxdeletionmarker", "method": "bm25"}, headers=main_h).json()["results"]
    names = [d["file_name"] for d in c.get(f"{P}/documents", headers=main_h).json()]
    check("DOC-22", "删除文档后不再出现在检索和列表", bool(hit_before) and not hit_after and "extra.md" not in names,
          (len(hit_before), len(hit_after), "extra.md" in names))

    # ---------------- SEARCH ----------------
    q = "dense retrieval dual encoder BM25 passage retrieval"
    for cid, method in [("SRCH-01", "bm25"), ("SRCH-02", "dense"), ("SRCH-03", "fixed"), ("SRCH-04", "dynamic"),
                        ("SRCH-05", "wiki"), ("SRCH-06", "evidence")]:
        r = c.post(f"{P}/search", json={"query": q, "method": method, "k": 5}, headers=main_h)
        ok = r.status_code == 200 and len(r.json().get("results", [])) > 0
        check(cid, f"检索方法 {method} 返回结果", ok, (r.status_code, r.text[:150]))
    r = c.post(f"{P}/search", json={"query": q, "method": "semantic", "k": 5}, headers=main_h)
    check("SRCH-07", "未安装语义模型时 semantic 返回 409 semantic_unavailable", r.status_code == 409 and code(r) == "semantic_unavailable", (r.status_code, code(r)))
    r = c.post(f"{P}/search", json={"query": q, "method": "evidence_semantic", "k": 5}, headers=main_h)
    check("SRCH-08", "evidence_semantic 同样提示语义模型不可用", r.status_code == 409 and code(r) == "semantic_unavailable", (r.status_code, code(r)))
    r = c.post(f"{P}/search", json={"query": q, "method": "bm25", "k": 10, "document_ids": [rag_id]}, headers=main_h)
    ids_in = {x["document_id"] for x in r.json().get("results", [])}
    check("SRCH-09", "document_ids 限定检索范围", r.status_code == 200 and ids_in <= {rag_id}, ids_in)
    r = c.post(f"{P}/search", json={"query": "a", "method": "bm25"}, headers=main_h)
    check("SRCH-10", "查询过短(1字符)返回 422", r.status_code == 422, r.status_code)
    r = c.post(f"{P}/search", json={"query": q, "method": "bm25", "k": 0}, headers=main_h)
    check("SRCH-11", "k=0 非法返回 422", r.status_code == 422, r.status_code)
    r = c.post(f"{P}/search", json={"query": q, "method": "bm25", "k": 50}, headers=main_h)
    check("SRCH-12", "k=50 上限可用", r.status_code == 200, r.status_code)
    r = c.post(f"{P}/search", json={"query": q, "method": "evidence", "query_mode": "rules"}, headers=main_h)
    check("SRCH-13", "evidence 检索 query_mode=rules 可用", r.status_code == 200, (r.status_code, r.text[:150]))

    # ---------------- ANSWER ----------------
    r = c.post(f"{P}/answers", json={"question": "What are in-batch negatives in dual encoder training?"}, headers=main_h)
    ans = r.json()
    check("ANS-01", "抽取式问答返回 answered 且带引用", r.status_code == 200 and ans.get("status") == "answered" and len(ans.get("citations", [])) >= 1,
          (r.status_code, ans.get("status"), ans.get("error")))
    cites = ans.get("citations", [])
    check("ANS-02", "全部引用通过原文回源核验", bool(cites) and all(x.get("verified") for x in cites), [x.get("verified") for x in cites])
    check("ANS-03", "回答带证据置信度评分", bool(ans.get("confidence")), ans.get("confidence"))
    ev_id = cites[0]["id"] if cites else None
    r = c.get(f"{P}/evidence/{ev_id}", headers=main_h)
    check("ANS-04", "证据详情可获取且核验通过", r.status_code == 200 and r.json()["verification"]["verified"], r.status_code)
    msg_id = ans.get("message_id")
    conv_id = ans.get("conversation_id")

    r = c.post(f"{P}/answers", json={"question": "What is the orbital eccentricity of Halley's comet?"}, headers=main_h)
    check("ANS-05", "库外问题返回 insufficient_evidence 且无引用", r.status_code == 200 and r.json().get("status") == "insufficient_evidence"
          and not r.json().get("citations"), (r.json().get("status"), len(r.json().get("citations", []))))
    r = c.post(f"{P}/answers", json={"question": "How is BM25 described as a baseline?", "conversation_id": conv_id}, headers=main_h)
    check("ANS-06", "追问沿用同一会话", r.status_code == 200 and r.json().get("conversation_id") == conv_id, r.text[:200])
    r = c.post(f"{P}/answers", json={"question": "What does dense retrieval encode?", "conversation_id": 999999}, headers=main_h)
    check("ANS-07", "不存在的会话返回 404", r.status_code == 404 and code(r) == "conversation_not_found", (r.status_code, code(r)))

    r = c.get(f"{P}/answers/{msg_id}", headers=main_h)
    check("ANS-08", "按 message_id 读取历史回答", r.status_code == 200 and r.json()["question"].startswith("What are in-batch"), r.status_code)
    r = c.post(f"{P}/answers/{msg_id}/feedback", json={"rating": 5, "comment": "useful"}, headers=main_h)
    fb = c.get(f"{P}/answers/{msg_id}", headers=main_h).json().get("feedback")
    check("ANS-09", "提交回答反馈并回读", r.status_code == 200 and fb and fb["rating"] == 5, fb)
    r = c.post(f"{P}/answers/{msg_id}/favorite?value=true", headers=main_h)
    fav = c.get(f"{P}/answers/{msg_id}", headers=main_h).json().get("favorite")
    check("ANS-10", "收藏回答", r.status_code == 200 and fav is True, (r.status_code, fav))
    r = c.get(f"{P}/answers/{msg_id}/export", headers=main_h)
    check("ANS-11", "导出回答为 Markdown 文本", r.status_code == 200 and "## 引用" in r.text and "What are in-batch" in r.text, r.text[:120])
    r = c.get(f"{P}/conversations", headers=main_h)
    check("ANS-12", "会话列表包含新会话", any(x["id"] == conv_id for x in r.json()), r.status_code)
    r = c.get(f"{P}/conversations/{conv_id}", headers=main_h)
    check("ANS-13", "会话详情包含消息记录", r.status_code == 200 and len(r.json()["messages"]) >= 3, r.status_code)

    r = c.post(f"{P}/answers", json={"question": "How does retrieval augmented generation use retrieved documents?", "retrieval_method": "wiki"}, headers=main_h)
    check("ANS-14", "检索策略 wiki 的问答可用", r.status_code == 200 and r.json().get("status") in {"answered", "insufficient_evidence"}, (r.status_code, r.text[:150]))
    r = c.post(f"{P}/answers", json={"question": "How does retrieval augmented generation use retrieved documents?", "retrieval_method": "evidence"}, headers=main_h)
    check("ANS-15", "检索策略 evidence 的问答可用", r.status_code == 200 and r.json().get("status") in {"answered", "insufficient_evidence"}, (r.status_code, r.text[:150]))
    r = c.post(f"{P}/answers", json={"question": "What does dense retrieval encode?", "document_ids": [dense_id]}, headers=main_h)
    sub_docs = {x.get("document_id") for x in r.json().get("citations", [])}
    check("ANS-16", "document_ids 限定问答引用范围", r.status_code == 200 and sub_docs <= {dense_id}, (sub_docs, r.status_code))
    r = c.get(f"{P}/evidence/not-a-real-evidence-id", headers=main_h)
    check("ANS-17", "不存在的证据 ID 返回 404", r.status_code == 404, r.status_code)
    r = c.post(f"{P}/answers", json={"question": "What are in-batch negatives in dual encoder training?", "engine": "llm"}, headers=main_h)
    if llm_on:
        aj = r.json() if r.status_code == 200 else {}
        check("ANS-18", "已配置 LLM 时 engine=llm 返回有效状态且引用通过校验",
              r.status_code == 200 and aj.get("status") in {"answered", "insufficient_evidence"}
              and all(x.get("verified") for x in aj.get("citations", [])),
              (r.status_code, aj.get("status"), r.text[:150]))
    else:
        check("ANS-18", "未配置 LLM 时 engine=llm 有明确状态", r.status_code == 200 and r.json().get("status") in {"answered", "insufficient_evidence", "model_unavailable"},
              (r.status_code, r.json().get("status"), r.text[:150]))
    r = c.post(f"{P}/answers", json={"question": "What are in-batch negatives in dual encoder training?"}, headers=viewer_h)
    check("ANS-19", "只读成员不能提问 403", r.status_code == 403, r.status_code)
    r = c.delete(f"{P}/conversations/{conv_id}", headers=main_h)
    gone = c.get(f"{P}/conversations/{conv_id}", headers=main_h)
    check("ANS-20", "删除会话后不可访问", r.status_code == 200 and gone.status_code == 404, (r.status_code, gone.status_code))

    # ---------------- COMPARISON ----------------
    r = c.post(f"{P}/comparisons", json={"claim": "Dense retrievers outperform BM25 for passage retrieval.",
                                          "document_ids": [dense_id, sparse_id]}, headers=main_h)
    cmp = r.json()
    check("CMP-01", "两篇论文观点比较返回观点/冲突等级", r.status_code == 200 and len(cmp.get("papers", [])) == 2
          and cmp.get("conflict", {}).get("level"), (r.status_code, r.text[:200]))
    cmp_id = cmp.get("id")
    r = c.post(f"{P}/comparisons", json={"claim": "Dense retrievers outperform BM25.", "document_ids": [dense_id]}, headers=main_h)
    check("CMP-02", "少于 2 篇文献被拒绝 422", r.status_code == 422, r.status_code)
    r = c.get(f"{P}/comparisons/{cmp_id}", headers=main_h)
    check("CMP-03", "按 ID 读取比较结果", r.status_code == 200 and r.json()["claim"].startswith("Dense retrievers"), r.status_code)
    r = c.get(f"{P}/comparisons", headers=main_h)
    check("CMP-04", "比较历史列表包含本次记录", any(x["id"] == cmp_id for x in r.json()), r.status_code)
    r = c.post(f"{P}/comparisons", json={"claim": "Dense retrievers outperform BM25.", "document_ids": [999999, 999998]}, headers=main_h)
    check("CMP-05", "不存在的文献无法比较 422", r.status_code == 422, (r.status_code, code(r)))
    r = c.post(f"{P}/comparisons", json={"claim": "Retrieval augmented generation improves factual accuracy.", "document_ids": [dense_id, sparse_id, rag_id]}, headers=main_h)
    check("CMP-06", "支持 3 篇以上论文比较", r.status_code == 200 and len(r.json().get("papers", [])) == 3, (r.status_code, r.text[:150]))
    r = c.post(f"{P}/comparisons", json={"claim": "Dense retrievers outperform BM25.", "document_ids": [dense_id, sparse_id]}, headers=viewer_h)
    check("CMP-07", "只读成员不能发起比较 403", r.status_code == 403, r.status_code)

    # ---------------- REVIEW ----------------
    r = c.post(f"{P}/reviews", json={"k": 2}, headers=main_h)
    rev = r.json()
    check("REV-01", "生成综述返回主题/草稿/来源", r.status_code == 200 and rev.get("topics") and rev.get("draft") and rev.get("sources"), (r.status_code, r.text[:150]))
    rev_id = rev.get("id")
    check("REV-02", "综述含年度分布", "2020" in rev.get("corpus_by_year", {}) and "2021" in rev.get("corpus_by_year", {}), rev.get("corpus_by_year"))
    r = c.get(f"{P}/reviews/{rev_id}", headers=main_h)
    check("REV-03", "读取综述详情", r.status_code == 200 and r.json()["revision"] == 1, (r.status_code, r.json().get("revision")))
    r = c.put(f"{P}/reviews/{rev_id}/draft", json={"draft": "edited draft v2", "base_revision": 1}, headers=main_h)
    check("REV-04", "保存草稿生成新修订", r.status_code == 200 and r.json().get("revision") == 2, r.text[:150])
    r = c.put(f"{P}/reviews/{rev_id}/draft", json={"draft": "stale", "base_revision": 1}, headers=main_h)
    check("REV-05", "旧修订号保存草稿返回 409 revision_conflict", r.status_code == 409 and code(r) == "revision_conflict", (r.status_code, code(r)))
    r = c.get(f"{P}/reviews/{rev_id}/revisions", headers=main_h)
    check("REV-06", "修订历史按版本倒序", r.status_code == 200 and [x["revision"] for x in r.json()] == [2, 1], r.text[:150])
    r = c.get(f"{P}/reviews/{rev_id}/bibtex", headers=main_h)
    check("REV-07", "导出 BibTeX", r.status_code == 200 and "@misc{paperscope" in r.text, r.status_code)
    r = c.get(f"{P}/trends", headers=main_h)
    check("REV-08", "趋势分析返回年度/主题/告警", r.status_code == 200 and "corpus_by_year" in r.json() and "topics" in r.json() and "warnings" in r.json(), r.status_code)
    r = c.get(f"{P}/reviews", headers=main_h)
    check("REV-09", "综述历史列表", any(x["id"] == rev_id for x in r.json()), r.status_code)
    r = c.get(f"{P}/trends", params={"year_from": 2020, "year_to": 2022}, headers=main_h)
    yrs = set(r.json().get("corpus_by_year", {}).keys())
    check("REV-10", "趋势分析按年份区间过滤", r.status_code == 200 and yrs <= {"2020", "2021"}, yrs)
    r = c.post(f"{P}/reviews", json={"k": 2}, headers=viewer_h)
    check("REV-11", "只读成员不能生成综述 403", r.status_code == 403, r.status_code)
    r = c.get(f"{P}/stats", headers=main_h)
    st = r.json()
    check("REV-12", "项目统计返回文献/问答/引用计数", r.status_code == 200 and st.get("documents", {}).get("n", 0) >= 5 and st.get("citations", 0) > 0, (r.status_code, str(st)[:200]))

    # 仅 1 篇文献的项目无法生成综述
    tiny_pid = c.post("/projects", json={"name": f"TC 单文献 {rnd}"}, headers=main_h).json()["id"]
    c.post(f"/projects/{tiny_pid}/documents", files=[("files", ("one.md", b"# One paper\n\nPublished 2020.\n\n## Abstract\n\nSingle paper content about retrieval.\n", "text/markdown"))], headers=main_h)
    wait_docs(c, tiny_pid, main_h)
    r = c.post(f"/projects/{tiny_pid}/reviews", json={"k": 2}, headers=main_h)
    check("REV-13", "文献不足时综述返回 422 insufficient_documents", r.status_code == 422 and code(r) == "insufficient_documents", (r.status_code, code(r)))
    c.delete(f"/projects/{tiny_pid}", headers=main_h)

    # ---------------- GRAPH ----------------
    r = c.get(f"{P}/graph", headers=main_h)
    g = r.json()
    paper_nodes = [n for n in g.get("nodes", []) if n["kind"] == "paper"]
    topic_nodes = [n for n in g.get("nodes", []) if n["kind"] == "topic"]
    check("KG-01", "知识图谱自动生成论文节点与主题节点", r.status_code == 200 and len(paper_nodes) >= 5 and len(topic_nodes) >= 1, (len(paper_nodes), len(topic_nodes)))
    check("KG-02", "自动生成图谱关系（标签归属等）", len(g.get("edges", [])) > 0, len(g.get("edges", [])))
    dense_node = next((n for n in paper_nodes if n.get("document_id") == dense_id), None)
    topic_node = next((n for n in topic_nodes if n["title"] == "dense"), topic_nodes[0] if topic_nodes else None)
    r = c.get(f"{P}/graph", params={"seed": dense_node["id"], "hops": 1}, headers=main_h)
    check("KG-03", "从种子节点做局部图查询", r.status_code == 200 and r.json().get("nodes"), r.status_code)
    r = c.get(f"{P}/graph", params={"kinds": "paper"}, headers=main_h)
    check("KG-04", "按节点类型过滤图谱", r.status_code == 200 and all(n["kind"] == "paper" for n in r.json().get("nodes", [])), r.status_code)
    r = c.get(f"{P}/graph/nodes/{dense_node['id']}", headers=main_h)
    check("KG-05", "节点详情含 wiki_id 与邻接子图", r.status_code == 200 and r.json().get("wiki_id") and "neighbors" in r.json(), r.status_code)

    r = c.post(f"{P}/wiki/pages", json={"title": "TC Method Alpha", "kind": "method", "description": "测试方法节点"}, headers=main_h)
    wA = r.json()
    check("WIKI-01", "新建 Wiki 页面（方法节点）", r.status_code == 201 and wA.get("revision") == 1 and wA.get("node_id"), r.text[:200])
    r = c.post(f"{P}/wiki/pages", json={"title": "TC Topic Beta", "kind": "topic"}, headers=main_h)
    wB = r.json()
    check("WIKI-02", "新建第二个 Wiki 页面（主题节点）", r.status_code == 201 and wB.get("id"), r.text[:150])
    method_node_id = wA["node_id"]

    # 边校验
    r = c.post(f"{P}/graph/edges", json={"source_id": dense_node["id"], "target_id": method_node_id, "relation": "USES_METHOD"}, headers=main_h)
    check("KG-06", "科研关系缺少原文证据被拒绝 400", r.status_code == 400 and code(r) == "source_required", (r.status_code, code(r)))
    text1 = c.get(f"{P}/documents/{dense_id}/pages/1", headers=main_h).json()["text"]
    anchor = {"document_id": dense_id, "page": 1, "char_start": 0, "char_end": min(90, len(text1)), "excerpt": text1[:90]}
    r = c.post(f"{P}/graph/edges", json={"source_id": dense_node["id"], "target_id": method_node_id, "relation": "USES_METHOD",
                                          "note": "test edge", "anchor": anchor}, headers=main_h)
    edge = r.json()
    check("KG-07", "带有效原文锚点的关系创建成功且核验通过", r.status_code == 201 and edge.get("evidence", {}).get("verification", {}).get("verified"), (r.status_code, r.text[:200]))
    r = c.post(f"{P}/graph/edges", json={"source_id": dense_node["id"], "target_id": method_node_id, "relation": "INVALID_REL"}, headers=main_h)
    check("KG-08", "非法关系类型返回 400", r.status_code == 400 and code(r) == "invalid_relation", (r.status_code, code(r)))
    r = c.post(f"{P}/graph/edges", json={"source_id": dense_node["id"], "target_id": dense_node["id"], "relation": "MENTIONS"}, headers=main_h)
    check("KG-09", "自环关系返回 400", r.status_code == 400 and code(r) == "invalid_relation", (r.status_code, code(r)))
    r = c.post(f"{P}/graph/paths", json={"source": dense_node["id"], "target": topic_node["id"], "hops": 2}, headers=main_h)
    check("KG-10", "图谱路径查询可用", r.status_code == 200, (r.status_code, r.text[:150]))
    r = c.post(f"{P}/graph/views", json={"title": "我的视图", "config": {"layout": "force", "limit": 100}}, headers=main_h)
    views = c.get(f"{P}/graph/views", headers=main_h).json()
    check("KG-11", "保存并列出图谱视图", r.status_code == 200 and any(v["title"] == "我的视图" for v in views), r.status_code)
    r = c.get(f"{P}/graph/edges/{edge['id']}", headers=main_h)
    check("KG-12", "读取关系详情", r.status_code == 200, r.status_code)
    r = c.delete(f"{P}/graph/edges/{edge['id']}", headers=main_h)
    check("KG-13", "删除自建关系成功", r.status_code == 200, r.status_code)
    meta_edge = next((e for e in g.get("edges", []) if e.get("origin") == "metadata"), None)
    if meta_edge:
        r = c.delete(f"{P}/graph/edges/{meta_edge['id']}", headers=main_h)
        check("KG-14", "派生关系不可手工删除 409", r.status_code == 409, (r.status_code, code(r)))
    else:
        check("KG-14", "派生关系不可手工删除 409", False, "no metadata edge found")
    r = c.post(f"{P}/graph/search", json={"question": "How are dual encoders trained with in-batch negatives?"}, headers=main_h)
    check("KG-15", "图谱检索返回 scope 与检索结果", r.status_code == 200 and "scope" in r.json() and "retrieval" in r.json(), (r.status_code, r.text[:150]))
    r = c.post(f"{P}/graph/answer", json={"question": "How are dual encoders trained with in-batch negatives?"}, headers=main_h)
    check("KG-16", "图谱问答返回回答与引用", r.status_code == 200 and r.json().get("status") in {"answered", "insufficient_evidence"} and "citations" in r.json(),
          (r.status_code, r.json().get("status")))
    r = c.post(f"{P}/claims/compare", json={"left": {"task": "QA", "dataset": "PopQA", "metric": "accuracy"},
                                             "right": {"task": "QA", "dataset": "NQ", "metric": "accuracy"}}, headers=main_h)
    check("KG-17", "条件感知的主张比较接口可用", r.status_code == 200 and isinstance(r.json(), dict), (r.status_code, r.text[:150]))
    r = c.post(f"{P}/knowledge/matrix", json={"document_ids": [dense_id, sparse_id]}, headers=main_h)
    check("KG-18", "多论文证据矩阵返回 5 个维度", r.status_code == 200 and len(r.json().get("dimensions", {})) == 5 and len(r.json().get("papers", [])) == 2,
          (r.status_code, r.text[:150]))
    r = c.get(f"{P}/knowledge/insights", headers=main_h)
    check("KG-19", "研究洞察返回年度分布/主题覆盖", r.status_code == 200 and r.json().get("yearly") and "coverage" in r.json(), r.status_code)
    r = c.get(f"{P}/knowledge/status", headers=main_h)
    stt = r.json()
    check("KG-20", "知识状态统计节点/关系/页面数且模型状态与配置一致",
          r.status_code == 200 and stt.get("nodes", 0) > 0 and stt.get("pages", 0) > 0 and stt.get("model") is llm_on,
          (r.status_code, str(stt)[:200]))

    # 编辑 Wiki 与链接
    md_a = f"# TC Method Alpha\n\nUses [[{wB['id']}|TC Topic Beta]] unique token wikimarker{rnd}."
    r = c.patch(f"{P}/wiki/pages/{wA['id']}", json={"title": wA["title"], "markdown": md_a, "base_revision": wA["revision"]}, headers=main_h)
    wA = r.json()
    check("WIKI-03", "编辑 Wiki 生成新修订", r.status_code == 200 and wA.get("revision") == 2, (r.status_code, wA.get("revision")))
    r = c.patch(f"{P}/wiki/pages/{wA['id']}", json={"title": wA["title"], "markdown": "stale", "base_revision": 1}, headers=main_h)
    check("WIKI-04", "旧修订号编辑返回 409", r.status_code == 409, (r.status_code, code(r)))
    r = c.get(f"{P}/wiki/pages/{wA['id']}/revisions", headers=main_h)
    check("WIKI-05", "Wiki 修订历史可查", r.status_code == 200 and len(r.json()) >= 2, r.status_code)
    r = c.get(f"{P}/wiki/pages/{wB['id']}", headers=main_h)
    check("WIKI-06", "Wiki 内部链接生成反向链接", r.status_code == 200 and any(b["id"] == wA["id"] for b in r.json().get("backlinks", [])), r.status_code)
    r = c.get(f"{P}/wiki/pages", params={"q": "Alpha"}, headers=main_h)
    check("WIKI-07", "Wiki 页面列表关键词过滤", r.status_code == 200 and any(x["id"] == wA["id"] for x in r.json()), r.status_code)
    r = c.get(f"{P}/wiki/lint", headers=main_h)
    check("WIKI-08", "Wiki 一致性检查可用", r.status_code == 200 and "unresolved_links" in r.json() and "isolated_pages" in r.json(), r.status_code)
    r = c.get(f"{P}/wiki/export", headers=main_h)
    ok_zip = False
    names_zip = []
    if r.status_code == 200:
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            names_zip = z.namelist()
            ok_zip = "00-index.md" in names_zip and "manifest.json" in names_zip
    check("WIKI-09", "导出 Obsidian Vault ZIP", r.status_code == 200 and ok_zip, (r.status_code, names_zip[:5]))
    r = c.post(f"{P}/search", json={"query": f"wikimarker{rnd}", "method": "wiki", "k": 8}, headers=main_h)
    check("WIKI-10", "Wiki 检索命中新修订内容", r.status_code == 200 and any(x["id"] == wA["id"] for x in r.json().get("wiki_results", [])), r.status_code)

    # 证据提案 -> 审核闭环
    raw = c.get(f"{P}/documents/{rag_id}/pages/1", headers=main_h).json()["text"]
    prop_anchor = {"document_id": rag_id, "page": 1, "char_start": 0, "char_end": min(90, len(raw)), "excerpt": raw[:90]}
    payload = {"page_id": wA["id"], "anchor": prop_anchor, "note": f"reviewedmarker{rnd}"}
    r = c.post(f"{P}/wiki/evidence-proposals", json=payload, headers=main_h)
    prop = r.json()
    check("WIKI-11", "提交 Wiki 证据提案", r.status_code == 201 and not prop.get("duplicate"), r.text[:150])
    r = c.post(f"{P}/wiki/evidence-proposals", json=payload, headers=main_h)
    check("WIKI-12", "重复证据提案被去重", r.status_code in {200, 201} and r.json().get("duplicate") is True, (r.status_code, r.text[:150]))
    r = c.post(f"{P}/knowledge/proposals/{prop['id']}/decision", json={"accept": True}, headers=main_h)
    check("WIKI-13", "审核接受提案后 Wiki 更新", r.status_code == 200 and r.json().get("revision", 0) >= 3, r.text[:150])
    r = c.post(f"{P}/search", json={"query": f"reviewedmarker{rnd}", "method": "wiki", "k": 8}, headers=main_h)
    check("WIKI-14", "审核后新内容可被 Wiki 检索命中", r.status_code == 200 and any(x["id"] == wA["id"] for x in r.json().get("wiki_results", [])), r.status_code)
    r = c.post(f"{P}/knowledge/proposals/{prop['id']}/decision", json={"accept": True}, headers=main_h)
    check("WIKI-15", "已处理提案不可重复审核 404", r.status_code == 404, r.status_code)

    # 过期提案：提交后编辑 Wiki 使 base_revision 失效
    stale_anchor = {"document_id": rag_id, "page": 1, "char_start": 5, "char_end": 65, "excerpt": raw[5:65]}
    r = c.post(f"{P}/wiki/evidence-proposals", json={"page_id": wA["id"], "anchor": stale_anchor, "note": "stale-proposal"}, headers=main_h)
    prop2 = r.json()
    cur = c.get(f"{P}/wiki/pages/{wA['id']}", headers=main_h).json()
    c.patch(f"{P}/wiki/pages/{wA['id']}", json={"title": cur["title"], "markdown": cur["markdown"] + "\n\nbump", "base_revision": cur["revision"]}, headers=main_h)
    r = c.post(f"{P}/knowledge/proposals/{prop2['id']}/decision", json={"accept": True}, headers=main_h)
    check("WIKI-16", "Wiki 已变更时接受旧提案返回 409", r.status_code == 409, (r.status_code, code(r)))
    r = c.post(f"{P}/knowledge/proposals/{prop2['id']}/decision", json={"accept": False, "reason": "stale"}, headers=main_h)
    check("WIKI-17", "拒绝提案不修改 Wiki", r.status_code == 200 and r.json().get("ok"), r.text[:150])
    r = c.get(f"{P}/knowledge/proposals", headers=main_h)
    states = {p["id"]: p["state"] for p in r.json()}
    check("WIKI-18", "提案列表反映审核状态", r.status_code == 200 and states.get(prop["id"]) == "accepted" and states.get(prop2["id"]) == "rejected", states)
    r = c.post(f"{P}/wiki/pages", json={"title": "viewer page", "kind": "topic"}, headers=viewer_h)
    check("WIKI-19", "只读成员不能创建 Wiki 页面 403", r.status_code == 403, r.status_code)
    r = c.get(f"{P}/wiki/pages/{wA['id']}", headers=outsider_h)
    check("WIKI-20", "非成员访问 Wiki 返回 404", r.status_code == 404, r.status_code)

    # ---------------- READER ----------------
    r = c.get(f"{P}/reader/{pdf_id}", headers=main_h)
    rd = r.json()
    check("READ-01", "阅读器初始状态", r.status_code == 200 and rd["document"]["id"] == pdf_id and rd["state"]["page"] == 1 and rd["wiki_id"], (r.status_code, str(rd)[:150]))
    r = c.put(f"{P}/reader/{pdf_id}/progress", json={"page": 2, "favorite": True}, headers=main_h)
    rd2 = c.get(f"{P}/reader/{pdf_id}", headers=main_h).json()
    check("READ-02", "阅读进度与收藏持久化", r.status_code == 200 and rd2["state"]["page"] == 2 and rd2["state"]["favorite"] in (True, 1), rd2["state"])
    pdf_text = c.get(f"{P}/documents/{pdf_id}/pages/1", headers=main_h).json()["text"]
    note_anchor = {"document_id": pdf_id, "page": 1, "char_start": 0, "char_end": min(60, len(pdf_text)), "excerpt": pdf_text[:60]}
    r = c.post(f"{P}/reader/{pdf_id}/notes", json={"body": "TC note", "anchor": note_anchor}, headers=main_h)
    note_id = r.json().get("id")
    rd3 = c.get(f"{P}/reader/{pdf_id}", headers=main_h).json()
    n0 = next((n for n in rd3["notes"] if n["id"] == note_id), None)
    check("READ-03", "创建带原文证据的笔记", r.status_code == 201 and n0 and n0["evidence"]["verification"]["verified"], (r.status_code, str(n0)[:150]))
    r = c.post(f"{P}/reader/{dense_id}/notes", json={"body": "wrong doc anchor", "anchor": note_anchor}, headers=main_h)
    check("READ-04", "锚点不属于当前文献返回 400", r.status_code == 400 and code(r) == "invalid_anchor", (r.status_code, code(r)))
    r = c.patch(f"{P}/reader/{pdf_id}/notes/{note_id}", json={"body": "TC note edited", "color": "blue"}, headers=main_h)
    rd4 = c.get(f"{P}/reader/{pdf_id}", headers=main_h).json()
    n1 = next((n for n in rd4["notes"] if n["id"] == note_id), None)
    check("READ-05", "编辑笔记内容与颜色", r.status_code == 200 and n1 and n1["body"] == "TC note edited" and n1["color"] == "blue", r.status_code)
    rdv = c.get(f"{P}/reader/{pdf_id}", headers=viewer_h).json()
    check("READ-06", "笔记仅自己可见", rdv["notes"] == [], rdv["notes"])
    r = c.delete(f"{P}/reader/{pdf_id}/notes/{note_id}", headers=main_h)
    rd5 = c.get(f"{P}/reader/{pdf_id}", headers=main_h).json()
    check("READ-07", "删除笔记", r.status_code == 200 and all(n["id"] != note_id for n in rd5["notes"]), r.status_code)

    # ---------------- JOBS / EXTERNAL ----------------
    r = c.post(f"{P}/knowledge/ingest", json={"document_ids": [dense_id]}, headers=main_h)
    if llm_on:
        job = r.json() if r.status_code in {200, 201, 202} else {}
        check("JOB-01", "已配置 LLM 时知识抽取任务可创建",
              r.status_code in {200, 201, 202} and bool(job.get("id") or job.get("job_id")),
              (r.status_code, r.text[:150]))
    else:
        check("JOB-01", "未配置 LLM 时知识抽取返回 409 model_unavailable", r.status_code == 409 and code(r) == "model_unavailable", (r.status_code, code(r)))
    r = c.get(f"{P}/knowledge/jobs", headers=main_h)
    check("JOB-02", "知识任务列表可查询", r.status_code == 200 and isinstance(r.json(), list), r.status_code)
    r = c.post(f"{P}/knowledge/jobs/999999/cancel", headers=main_h)
    check("JOB-03", "取消不存在的任务为空操作 200", r.status_code == 200, r.status_code)
    r = c.post(f"{P}/knowledge/jobs/999999/retry", headers=main_h)
    check("JOB-04", "不可重试任务返回 409", r.status_code == 409, (r.status_code, code(r)))
    r = c.post(f"{P}/knowledge/external", json={"doi": "not-a-doi", "title": "x"}, headers=main_h)
    check("JOB-05", "非法 DOI 返回 400 invalid_doi", r.status_code == 400 and code(r) == "invalid_doi", (r.status_code, code(r)))
    body = {"doi": "10.1145/3397271.3401233", "title": "External Test Paper", "authors": "A. Author", "year": 2020, "venue": "SIGIR"}
    r = c.post(f"{P}/knowledge/external", json=body, headers=main_h)
    ext = r.json()
    r2 = c.post(f"{P}/knowledge/external", json=body, headers=main_h)
    check("JOB-06", "外部论文元数据创建与重复去重", r.status_code == 201 and ext.get("wiki_id") and r2.json().get("id") == ext.get("id"),
          (r.status_code, r.text[:150], r2.text[:150]))
    r = c.post(f"{P}/knowledge/discover", json={"query": "retrieval augmented generation"}, headers=main_h)
    check("JOB-07", "外部元数据检索（Crossref，外部依赖）", r.status_code in {200, 503}, (r.status_code, r.text[:150]))

    # ---------------- SYSTEM ----------------
    r = c.get("/health")
    check("SYS-01", "健康检查返回 ok", r.status_code == 200 and r.json() == {"status": "ok"}, r.text[:120])
    r = c.get("/system", headers=main_h)
    check("SYS-02", "系统信息返回引擎与版本", r.status_code == 200 and "engines" in r.json() and "versions" in r.json(), r.status_code)
    r = c.get("/evaluation/runs", headers=main_h)
    check("SYS-03", "评测运行列表可访问", r.status_code == 200 and isinstance(r.json(), list), r.status_code)
    r = c.get("/evaluation/runs/bad!id", headers=main_h)
    check("SYS-04", "非法 run_id 被拒绝 400", r.status_code in {400, 404}, (r.status_code, code(r)))
    r = c.get("/evaluation/runs/no-such-run-xyz", headers=main_h)
    check("SYS-05", "不存在的评测记录返回 404", r.status_code == 404, r.status_code)
    r = c.post("/evaluation/runs", headers=main_h)
    check("SYS-06", "普通用户不能启动评测任务 403", r.status_code == 403, r.status_code)

    # ---------------- 删除项目（回归） ----------------
    r = c.delete(P, headers=main_h)
    gone = c.get(P, headers=main_h)
    check("PROJ-14", "删除含问答引用/图谱/Wiki 的项目成功", r.status_code == 200 and gone.status_code == 404, (r.status_code, gone.status_code, r.text[:150]))

    # summary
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
