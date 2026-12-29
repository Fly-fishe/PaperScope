"""Semantic-baseline verification for PaperScope (run against a live server).

    DATA_DIR=data/dev_v2 python scripts/semantic_check.py [--base http://127.0.0.1:8011]

Requires the quantized embed/rerank models under data/models (see scripts/fetch_semantic_models.py).
The script creates its own project, builds its semantic index with scripts/build_semantic_index.py
and checks semantic / evidence_semantic retrieval, citation anchoring and stale-index detection.
"""
import argparse
import hashlib
import json
import os
import random
import string
import subprocess
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8011/api/v1"
ROOT = Path(__file__).resolve().parents[1]
RESULTS_FILE = Path(__file__).with_name("semantic_check_results.json")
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


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


DOCS = {
    "dense.md": """# Dense retrieval with dual encoders

Published 2020.

## Abstract

Dense passage retrieval encodes questions and passages with separate neural encoders and searches the
passage index by inner product. A dual encoder trained on question-passage pairs improves recall over
BM25 on open-domain question answering benchmarks.

## Method

We train two BERT encoders, one for questions and one for passages, with a contrastive loss over
positive and hard negative passages.
""",
    "sparse.md": """# Sparse lexical retrieval with BM25

Published 2019.

## Abstract

BM25 is a bag-of-words ranking function that scores documents by term frequency and inverse document
frequency. It does not require any training and remains a strong baseline in information retrieval.

## Results

BM25 is robust across domains, although dense retrievers can be better in-domain.
""",
    "rag.md": """# Retrieval augmented generation for language models

Published 2023.

## Abstract

Retrieval augmented generation prepends retrieved documents to the input of a language model. Adding
retrieved documents improves factual accuracy on knowledge intensive tasks. However, adding too many
documents can degrade performance because the language model struggles to use information in the
middle of long contexts.

## Limitations

Our study is limited to English Wikipedia; future work should evaluate other corpora and languages.
""",
    "context.md": """# How language models use long contexts

Published 2024.

## Abstract

Language models do not robustly use information in long input contexts. Performance degrades when
relevant documents are placed in the middle of the context, and adding more retrieved documents does
not always improve accuracy. Retrieval augmented generation therefore needs careful selection of a
few relevant passages.

## Conclusion

We show that position of evidence matters and leave better context selection to future research.
""",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--data-dir", default=str(ROOT / "data" / "dev_v2"))
    args = parser.parse_args()
    global BASE
    BASE = args.base.rstrip("/") + "/api/v1"
    models = ROOT / "data" / "models"

    # ---------------- model manifests ----------------
    manifests_ok = True
    manifest_detail = []
    for role in ("embed", "rerank"):
        mf = models / role / "manifest.json"
        if not mf.is_file():
            manifests_ok = False
            manifest_detail.append(f"{role}: manifest missing")
            continue
        data = json.loads(mf.read_text())
        for name, expected in data.get("files", data.get("sha256", {})).items():
            path = models / role / name
            actual = sha256(path) if path.is_file() else "missing"
            if actual != expected:
                manifests_ok = False
                manifest_detail.append(f"{role}/{name}: {actual[:12]} != {expected[:12]}")
    check("SEM-01", "embed/rerank  quantized ONNX 模型与 manifest 校验通过", manifests_ok, manifest_detail)

    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    c = httpx.Client(base_url=BASE, timeout=600)
    r = c.post("/auth/register", json={"username": f"sem_{rnd}", "email": f"sem_{rnd}@example.test", "password": "password123"})
    h = {"Authorization": "Bearer " + r.json()["token"]}
    pid = c.post("/projects", json={"name": f"SEM 语义基线验证 {rnd}"}, headers=h).json()["id"]
    P = f"/projects/{pid}"

    def wait_docs(timeout=120):
        deadline = time.time() + timeout
        docs = []
        while time.time() < deadline:
            docs = c.get(f"{P}/documents", headers=h).json()
            if docs and all(d["status"] in ("indexed", "failed") for d in docs):
                return docs
            time.sleep(0.5)
        return docs

    try:
        files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
        c.post(f"{P}/documents", files=files, headers=h)
        docs = wait_docs()
        by_name = {d["file_name"]: d for d in docs}
        dense_id = by_name["dense.md"]["id"]
        indexed = len(docs) == 4 and all(d["status"] == "indexed" for d in docs)

        st = c.get(f"{P}/knowledge/status", headers=h).json()
        r1 = c.post(f"{P}/search", json={"query": "dual encoder passage retrieval", "method": "semantic", "k": 5}, headers=h)
        r2 = c.post(f"{P}/search", json={"query": "dual encoder passage retrieval", "method": "evidence_semantic", "k": 5}, headers=h)
        check("SEM-02", "未构建语义索引时状态 semantic=false 且检索返回 409 semantic_unavailable",
              indexed and st.get("semantic") is False and r1.status_code == 409 and code(r1) == "semantic_unavailable"
              and r2.status_code == 409 and code(r2) == "semantic_unavailable",
              (indexed, st.get("semantic"), r1.status_code, code(r1), r2.status_code, code(r2)))

        def build_index():
            env = dict(os.environ, DATA_DIR=args.data_dir)
            p = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_semantic_index.py"), "--project", str(pid)],
                               cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=600)
            return p

        b1 = build_index()
        chunks = 0
        for line in b1.stdout.splitlines():
            if line.startswith("Indexed semantic chunks"):
                chunks = int(line.split()[-1])
        check("SEM-03", "build_semantic_index.py 构建语义索引成功且块数 > 0",
              b1.returncode == 0 and chunks > 0, (b1.returncode, b1.stdout[-200:], b1.stderr[-200:]))

        st = c.get(f"{P}/knowledge/status", headers=h).json()
        check("SEM-04", "构建后 /knowledge/status 报告 semantic=true", st.get("semantic") is True, st)

        t0 = time.perf_counter()
        rs = c.post(f"{P}/search", json={"query": "Which retrieval model encodes questions and passages with two BERT encoders?", "method": "semantic", "k": 5}, headers=h)
        elapsed = (time.perf_counter() - t0) * 1000
        sj = rs.json() if rs.status_code == 200 else {}
        sres = sj.get("results", [])
        top_ids = [x.get("document_id") for x in sres]
        check("SEM-05", "semantic 检索返回结果且携带模型元信息与排序分",
              rs.status_code == 200 and len(sres) > 0 and sj.get("method") == "semantic"
              and "semantic_models" in sj and "final_score" in sres[0] and "cosine" in sres[0],
              (rs.status_code, rs.text[:200]))
        check("SEM-06", "语义检索对同义改写问题将 dense.md 排在首位（Top-3 内）",
              dense_id in top_ids[:3] and (top_ids[0] == dense_id if top_ids else False),
              {"top_ids": top_ids, "dense_id": dense_id, "elapsed_ms": round(elapsed)})

        rsc = c.post(f"{P}/search", json={"query": "双编码器如何检索相关段落？", "method": "semantic", "k": 5}, headers=h)
        scj = rsc.json() if rsc.status_code == 200 else {}
        check("SEM-07", "中文问题使用 semantic 检索返回 200 且非空",
              rsc.status_code == 200 and len(scj.get("results", [])) > 0,
              (rsc.status_code, rsc.text[:160]))

        re = c.post(f"{P}/search", json={"query": "What happens when too many retrieved documents are added?", "method": "evidence_semantic", "k": 5, "query_mode": "rules"}, headers=h)
        ej = re.json() if re.status_code == 200 else {}
        eres = ej.get("results", [])
        check("SEM-08", "evidence_semantic 检索返回带证据身份字段的结果",
              re.status_code == 200 and len(eres) > 0 and all(k in eres[0] for k in ("evidence_id", "char_start", "char_end", "text"))
              and ej.get("method") in ("evidence_semantic", "semantic"),
              (re.status_code, re.text[:200]))

        ra = c.post(f"{P}/answers", json={"question": "Does dense passage retrieval improve recall over BM25?",
                                          "retrieval_method": "evidence_semantic", "engine": "extractive"}, headers=h, timeout=600)
        aj = ra.json() if ra.status_code == 200 else {}
        cites = aj.get("citations", [])
        check("SEM-09", "evidence_semantic 问答返回带引用回答且引用锚点全部通过校验",
              ra.status_code == 200 and aj.get("status") == "answered" and len(cites) > 0
              and all(x.get("verified") for x in cites),
              (ra.status_code, aj.get("status"), len(cites), ra.text[:160]))

        new_doc = "# Neural reranking of passages\n\nPublished 2021.\n\n## Abstract\n\nA cross encoder reranks retrieved passages by scoring each query-passage pair jointly.\n"
        c.post(f"{P}/documents", files=[("files", ("rerank.md", new_doc.encode(), "text/markdown"))], headers=h)
        docs2 = wait_docs()
        stale_ok = any(d["file_name"] == "rerank.md" and d["status"] == "indexed" for d in docs2)
        rst = c.post(f"{P}/search", json={"query": "cross encoder reranking", "method": "semantic", "k": 5}, headers=h)
        stale_msg = (rst.json().get("error", {}).get("message", "") if rst.status_code != 200 else "")
        check("SEM-10", "文档变更后语义索引过期，检索返回 409 并提示重建",
              stale_ok and rst.status_code == 409 and code(rst) == "semantic_unavailable" and "stale" in stale_msg.lower(),
              (stale_ok, rst.status_code, code(rst), stale_msg))

        b2 = build_index()
        rst2 = c.post(f"{P}/search", json={"query": "cross encoder reranking", "method": "semantic", "k": 5}, headers=h)
        check("SEM-11", "重建语义索引后检索恢复 200", b2.returncode == 0 and rst2.status_code == 200 and len(rst2.json().get("results", [])) > 0,
              (b2.returncode, rst2.status_code, rst2.text[:160]))

        ra2 = c.post(f"{P}/answers", json={"question": "What does a cross encoder do when reranking passages?", "retrieval_method": "evidence", "engine": "extractive"}, headers=h, timeout=600)
        check("SEM-12", "默认（非语义）evidence 问答不受语义索引重建影响", ra2.status_code == 200, (ra2.status_code, ra2.text[:160]))
    finally:
        try:
            c.delete(f"{P}", headers=h)
        except Exception:
            pass

    passed = sum(1 for x in results if x["status"] == "PASS")
    print(f"\nTOTAL {len(results)} PASS {passed} FAIL {len(results) - passed}")
    RESULTS_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
