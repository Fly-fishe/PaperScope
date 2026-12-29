"""LLM integration verification against a live server configured with DeepSeek.

    DATA_DIR=data/dev_v2 python scripts/llm_check.py [--base http://127.0.0.1:8011]

Requires LLM_BASE_URL / LLM_MODEL / LLM_API_KEY in .env (see docs/系统说明.md). Verifies:
real LLM answering (English/Chinese), abstention on out-of-corpus questions, LLM query
normalization, LLM claim comparison with structured conditions, knowledge-ingest job and
human proposal review, and the evidence_semantic + LLM answer chain.
"""
import argparse
import json
import os
import random
import re
import string
import subprocess
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8011/api/v1"
ROOT = Path(__file__).resolve().parents[1]
RESULTS_FILE = Path(__file__).with_name("llm_check_results.json")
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


def wait_docs(c, P, h, names, timeout=180):
    deadline = time.time() + timeout
    docs = []
    while time.time() < deadline:
        docs = c.get(f"{P}/documents", headers=h).json()
        if docs and all(d["status"] in ("indexed", "failed") for d in docs) and all(
                any(d["file_name"] == n for d in docs) for n in names):
            return docs
        time.sleep(0.5)
    return docs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--data-dir", default=str(ROOT / "data" / "dev_v2"))
    args = parser.parse_args()
    global BASE
    BASE = args.base.rstrip("/") + "/api/v1"

    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    c = httpx.Client(base_url=BASE, timeout=300)
    r = c.post("/auth/register", json={"username": f"llm_{rnd}", "email": f"llm_{rnd}@example.test", "password": "password123"})
    h = {"Authorization": "Bearer " + r.json()["token"]}
    info = c.get("/system", headers=h).json()
    llm_on = bool(info.get("engines", {}).get("llm"))
    check("LLM-01", "已配置 DeepSeek：/system 报告 llm 引擎可用且返回模型名",
          llm_on and bool(info.get("llm_model")), (info.get("engines"), info.get("llm_model")))
    if not llm_on:
        print("LLM not configured; remaining checks skipped.")
        RESULTS_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2))
        sys.exit(1)

    pid = c.post("/projects", json={"name": f"LLM 验证 {rnd}"}, headers=h).json()["id"]
    P = f"/projects/{pid}"
    try:
        paper_a = (ROOT / "data/demo_papers/dpr.pdf").read_bytes()
        paper_b = (ROOT / "data/demo_papers/rocketqa.pdf").read_bytes()
        c.post(f"{P}/documents", files=[("files", ("dpr.pdf", paper_a, "application/pdf")),
                                        ("files", ("rocketqa.pdf", paper_b, "application/pdf"))], headers=h)
        docs = wait_docs(c, P, h, ["dpr.pdf", "rocketqa.pdf"])
        docs_ok = len(docs) == 2 and all(d["status"] == "indexed" for d in docs)
        by_name = {d["file_name"]: d for d in docs}
        dpr_id = by_name.get("dpr.pdf", {}).get("id")
        rocket_id = by_name.get("rocketqa.pdf", {}).get("id")

        # ---------------- LLM answers ----------------
        t0 = time.perf_counter()
        ra = c.post(f"{P}/answers", json={"question": "Does dense passage retrieval improve recall over BM25 on open-domain question answering?",
                                          "engine": "llm", "retrieval_method": "evidence", "fallback": False}, headers=h)
        aj = ra.json() if ra.status_code == 200 else {}
        cites = aj.get("citations", [])
        stmts = aj.get("statements", [])
        ids = {x["id"] for x in cites}
        en_ok = (docs_ok and ra.status_code == 200 and aj.get("status") == "answered" and aj.get("generator") == "llm"
                 and len(stmts) > 0 and len(cites) > 0 and all(x.get("verified") for x in cites)
                 and all(s.get("evidence_ids") and set(s["evidence_ids"]) <= ids and s.get("verified") for s in stmts))
        check("LLM-02", "DeepSeek 英文科研问答返回带校验引用的回答（无抽取式回退）", en_ok,
              (docs_ok, ra.status_code, aj.get("status"), aj.get("generator"), len(stmts), len(cites), aj.get("warnings")))

        t1 = time.perf_counter()
        rc = c.post(f"{P}/answers", json={"question": "稠密段落检索如何提升开放域问答的召回率？",
                                          "engine": "llm", "retrieval_method": "evidence", "fallback": False}, headers=h)
        cj = rc.json() if rc.status_code == 200 else {}
        ccites = cj.get("citations", [])
        cn_ok = (rc.status_code == 200 and cj.get("status") == "answered" and cj.get("generator") == "llm"
                 and bool(re.search(r"[\u4e00-\u9fff]", cj.get("answer", "")))
                 and len(ccites) > 0 and all(x.get("verified") for x in ccites))
        check("LLM-03", "中文问题由 DeepSeek 以中文作答且引用通过校验", cn_ok,
              (rc.status_code, cj.get("status"), cj.get("generator"), cj.get("answer", "")[:120], len(ccites), cj.get("warnings")))

        ro = c.post(f"{P}/answers", json={"question": "What did these papers establish about a novel vaccine for malaria in penguins?",
                                          "engine": "llm", "retrieval_method": "evidence", "fallback": False}, headers=h)
        oj = ro.json() if ro.status_code == 200 else {}
        check("LLM-04", "库外问题 DeepSeek 返回 insufficient_evidence 且不伪造引用",
              ro.status_code == 200 and oj.get("status") == "insufficient_evidence" and oj.get("generator") == "llm"
              and len(oj.get("citations", [])) == 0,
              (ro.status_code, oj.get("status"), oj.get("generator"), oj.get("answer", "")[:120]))

        # ---------------- LLM query normalization ----------------
        rn = c.post(f"{P}/search", json={"query": "稠密检索在零样本设置下如何编码问题和段落？", "method": "evidence",
                                         "k": 5, "query_mode": "llm"}, headers=h)
        nj = rn.json() if rn.status_code == 200 else {}
        qn = nj.get("query_normalization", {})
        eff = nj.get("effective_query", "")
        slots = nj.get("evidence_trace", {}).get("requirements", [])
        check("LLM-05", "LLM 查询规范化：中文问题转英文查询并抽取实体/条件槽位",
              rn.status_code == 200 and qn.get("mode") == "llm" and qn.get("fallback") is False
              and bool(eff) and eff != "稠密检索在零样本设置下如何编码问题和段落？" and eff.isascii()
              and len(slots) > 0 and any(s.get("kind") in ("entity", "condition") for s in slots),
              (rn.status_code, qn, eff, slots[:3]))
        check("LLM-06", "LLM 规范化后的 evidence 检索返回带证据身份的结果",
              rn.status_code == 200 and len(nj.get("results", [])) > 0
              and all(k in nj["results"][0] for k in ("evidence_id", "char_start", "char_end", "text")),
              (rn.status_code, len(nj.get("results", []))))

        # ---------------- LLM claim comparison ----------------
        rcmp = c.post(f"{P}/comparisons", json={"claim": "Dense retrievers outperform BM25 for passage retrieval.",
                                               "document_ids": [dpr_id, rocket_id], "engine": "llm"}, headers=h)
        cj2 = rcmp.json() if rcmp.status_code == 200 else {}
        papers = cj2.get("papers", [])
        llm_papers = [p for p in papers if p.get("classifier") == "llm"]
        cond_ok = all(isinstance(p.get("structured_conditions"), dict) for p in llm_papers)
        check("LLM-07", "LLM 观点比较：分类器为 llm 并输出结构化条件字段",
              rcmp.status_code == 200 and len(papers) == 2 and len(llm_papers) > 0 and cond_ok
              and any(set(p["structured_conditions"]) for p in llm_papers),
              (rcmp.status_code, [(p.get("title", "")[:30], p.get("label"), p.get("classifier"), p.get("structured_conditions")) for p in papers],
               cj2.get("warnings")))

        # ---------------- LLM knowledge ingest + human review ----------------
        rj = c.post(f"{P}/knowledge/ingest", json={"document_ids": [dpr_id]}, headers=h)
        job_id = rj.json().get("job_id") if rj.status_code in {200, 201, 202} else None
        job = None
        if job_id:
            deadline = time.time() + 240
            while time.time() < deadline:
                jobs = c.get(f"{P}/knowledge/jobs", headers=h).json()
                job = next((j for j in jobs if j["id"] == job_id), None)
                if job and job["state"] in ("completed", "failed", "cancelled"):
                    break
                time.sleep(2)
        check("LLM-08", "知识抽取任务创建并完成（DeepSeek 抽取方法/数据集/指标/主张）",
              rj.status_code in {200, 201, 202} and job is not None and job["state"] == "completed" and job.get("progress") == 100,
              (rj.status_code, rj.text[:150], job and job.get("state"), job and job.get("error_message")))

        proposals = [p for p in c.get(f"{P}/knowledge/proposals", headers=h).json() if p.get("job_id") == job_id] if job_id else []
        ev_ok = bool(proposals) and all(
            (p.get("evidence") or {}).get("verification", {}).get("verified") for p in proposals)
        payload_ok = bool(proposals) and all(
            p["payload"].get("kind") in {"method", "dataset", "metric", "claim"}
            and p["payload"].get("title") and p["payload"].get("condition") for p in proposals)
        check("LLM-09", "抽取候选均带原文锚点且锚点校验通过、字段完整",
              ev_ok and payload_ok, {"count": len(proposals), "ev_ok": ev_ok, "payload_ok": payload_ok,
                                     "sample": proposals[0]["payload"] if proposals else None})

        accept_id = proposals[0]["id"] if proposals else None
        ra2 = c.post(f"{P}/knowledge/proposals/{accept_id}/decision", json={"accept": True, "reason": "llm-check"}, headers=h) if accept_id else None
        after_accept = None
        if accept_id:
            after_accept = next((p for p in c.get(f"{P}/knowledge/proposals", headers=h).json() if p["id"] == accept_id), None)
        graph_nodes = []
        if after_accept and after_accept["state"] == "accepted":
            g = c.get(f"{P}/graph?limit=500", headers=h).json()
            nodes = g.get("nodes", [])
            graph_nodes = [n for n in nodes if n.get("title") == after_accept["payload"]["title"]]
        check("LLM-10", "人工审核接受候选后状态变为 accepted 并生成图谱节点/边",
              ra2 is not None and ra2.status_code == 200 and after_accept is not None and after_accept["state"] == "accepted"
              and len(graph_nodes) > 0,
              (ra2.status_code if ra2 is not None else None, after_accept and after_accept["state"], len(graph_nodes)))

        reject_id = next((p["id"] for p in proposals if p["id"] != accept_id), None)
        rr = c.post(f"{P}/knowledge/proposals/{reject_id}/decision", json={"accept": False, "reason": "证据不足"}, headers=h) if reject_id else None
        after_reject = next((p for p in c.get(f"{P}/knowledge/proposals", headers=h).json() if p["id"] == reject_id), None) if reject_id else None
        check("LLM-11", "人工审核拒绝候选后状态变为 rejected 且记录原因",
              rr is not None and rr.status_code == 200 and after_reject is not None and after_reject["state"] == "rejected"
              and after_reject.get("reason") == "证据不足",
              (rr.status_code if rr is not None else None, after_reject and after_reject.get("state"), after_reject and after_reject.get("reason")))

        # ---------------- evidence_semantic + LLM chain ----------------
        env = dict(os.environ, DATA_DIR=args.data_dir)
        b = subprocess.run([sys.executable, str(ROOT / "scripts/build_semantic_index.py"), "--project", str(pid)],
                           cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=600)
        t3 = time.perf_counter()
        rs = c.post(f"{P}/answers", json={"question": "Compare dense passage retrieval and RocketQA in terms of training and negative sampling.",
                                          "engine": "llm", "retrieval_method": "evidence_semantic", "fallback": False}, headers=h, timeout=300)
        sj = rs.json() if rs.status_code == 200 else {}
        scites = sj.get("citations", [])
        sem_ok = (b.returncode == 0 and rs.status_code == 200 and sj.get("status") == "answered"
                  and sj.get("generator") == "llm" and len(scites) > 0 and all(x.get("verified") for x in scites)
                  and sj.get("config", {}).get("retrieval_method") == "evidence_semantic")
        check("LLM-12", "evidence_semantic + DeepSeek 端到端问答返回全部校验通过的引用",
              sem_ok, (b.returncode, rs.status_code, sj.get("status"), sj.get("generator"),
                       sj.get("config", {}).get("retrieval_method"), len(scites), sj.get("warnings")))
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
