"""Functional verification for the PaperScope innovation points (P1/P2/P3).

    python scripts/innovation_check.py [--base http://127.0.0.1:8011]

Covers: evidence identity & dedupe, query requirement/condition slots, budgeted
coverage selection, query-conditioned graph expansion, condition-aware claim
comparison, and version-aware incremental Wiki maintenance.
"""
import argparse
import json
import random
import string
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8011/api/v1"
RESULTS_FILE = Path(__file__).with_name("innovation_check_results.json")
results = []


def check(cid, desc, cond, detail=""):
    status = "PASS" if cond else "FAIL"
    results.append({"id": cid, "desc": desc, "status": status, "detail": str(detail)[:400]})
    print(f"{status} {cid} {desc}" + (f" :: {detail}" if (detail and not cond) else ""))


DOCS = {
    "dense.md": """# Dense retrieval with dual encoders

Published 2020.

## Abstract

Dense retrieval encodes questions and passages with two separate BERT encoders and ranks passages by the inner
product of their embeddings. Our dual encoder outperforms BM25 lexical matching by a large margin on open-domain
question answering benchmarks. Training uses in-batch negatives, which makes every other passage in the batch a
negative example for the question. We report recall at multiple cutoffs and study zero-shot transfer to unseen
collections, where performance drops sharply.

## Conclusion

We show that a dual encoder trained on question and passage pairs is an effective retriever for open-domain
question answering. Future work should study how dual encoders transfer to new domains without labeled data.
""",
    "sparse.md": """# Revisiting lexical BM25 baselines

Published 2021.

## Abstract

Lexical BM25 matching remains a strong baseline for passage retrieval. In zero-shot settings on out-of-domain
collections, BM25 often outperforms dense retrievers that were trained on a single dataset. Dense retrievers fail
to generalize when the vocabulary of the target domain differs from the training data. We report recall on
unseen collections to compare the two families.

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
    r = c.post("/auth/register", json={"username": f"inno_{rnd}", "email": f"inno_{rnd}@example.test", "password": "password123"})
    h = {"Authorization": "Bearer " + r.json()["token"]}
    llm_on = c.get("/system", headers=h).json().get("engines", {}).get("llm", False)
    pid = c.post("/projects", json={"name": f"INNO 创新点验证 {rnd}"}, headers=h).json()["id"]
    P = f"/projects/{pid}"
    files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
    c.post(f"{P}/documents", files=files, headers=h)
    deadline = time.time() + 90
    while time.time() < deadline:
        docs = c.get(f"{P}/documents", headers=h).json()
        if docs and all(d["status"] in ("indexed", "failed") for d in docs):
            break
        time.sleep(0.5)
    by_name = {d["file_name"]: d for d in docs}
    dense_id, sparse_id, rag_id, ctx_id = (by_name[n]["id"] for n in ("dense.md", "sparse.md", "rag.md", "context.md"))
    c.patch(f"{P}/documents/{dense_id}", json={"tags": ["retrieval"]}, headers=h)

    pdf_bytes = (Path(__file__).resolve().parents[1] / "data/demo_papers/dpr.pdf").read_bytes()
    c.post(f"{P}/documents", files=[("files", ("dpr.pdf", pdf_bytes, "application/pdf"))], headers=h)
    deadline = time.time() + 120
    while time.time() < deadline:
        docs = c.get(f"{P}/documents", headers=h).json()
        pdf_doc = next((d for d in docs if d["file_name"] == "dpr.pdf"), None)
        if pdf_doc and pdf_doc["status"] in ("indexed", "failed"):
            break
        time.sleep(0.5)
    pdf_id = pdf_doc["id"] if pdf_doc else None
    all_doc_ids = {dense_id, sparse_id, rag_id, ctx_id, pdf_id}

    # ---------------- P1: evidence identity ----------------
    def evidence_search(query, k=5, document_ids=None, strategy=None):
        body = {"query": query, "method": "evidence", "k": k, "query_mode": "rules"}
        if document_ids:
            body["document_ids"] = document_ids
        if strategy:
            body["strategy"] = strategy
        res = c.post(f"{P}/search", json=body, headers=h)
        assert res.status_code == 200, res.text
        return res.json()

    s1 = evidence_search("Does dense retrieval improve recall in zero-shot settings?", k=5)
    s2 = evidence_search("Does dense retrieval improve recall in zero-shot settings?", k=5)
    ids1 = [x["evidence_id"] for x in s1["results"]]
    ids2 = [x["evidence_id"] for x in s2["results"]]
    check("INNO-01", "证据身份稳定：同一检索重复运行 evidence_id 集合一致", ids1 == ids2, (ids1, ids2))

    parts = [x["evidence_id"].split(":") for x in s1["results"]]
    fmt_ok = all(len(p) == 6 and p[0].isdigit() and len(p[1]) == 64 and p[2].isdigit()
                 and p[3].isdigit() and p[4].isdigit() and len(p[5]) == 64 for p in parts)
    sha_ok = all(x["evidence_id"].split(":")[1] == x["document_sha256"] for x in s1["results"])
    check("INNO-02", "证据身份绑定文档哈希/页码/字符跨度/文本哈希", bool(parts) and fmt_ok and sha_ok, parts[:1])

    check("INNO-03", "返回结果的证据身份唯一（无重复 evidence_id）", len(ids1) == len(set(ids1)) and len(ids1) > 0, ids1)
    trace = s1["evidence_trace"]
    raw_n = trace["candidate_count_before_budget"]
    pool_n = s1["pool_size"]
    expected_dup = round(1 - pool_n / raw_n, 4) if raw_n and pool_n < trace["candidate_budget"] else None
    check("INNO-04", "同源证据归并率与候选池统计一致",
          expected_dup is None and s1["duplicate_ratio"] >= 0 or (expected_dup is not None and abs(s1["duplicate_ratio"] - expected_dup) < 1e-3),
          (s1["duplicate_ratio"], expected_dup, raw_n, pool_n, trace["candidate_budget"]))

    big = evidence_search("dense retrieval dual encoders BM25 lexical matching recall zero-shot", k=10)
    same_doc = evidence_search("dense retrieval dual encoders BM25 lexical matching recall zero-shot",
                               k=10, document_ids=[pdf_id], strategy="fixed")
    pairs = {}
    for x in same_doc["results"]:
        pairs.setdefault((x["document_id"], x["page"]), []).append((x["char_start"], x["char_end"], x["evidence_id"]))
    multi = {k: v for k, v in pairs.items() if len(v) > 1}
    distinct_ok = bool(multi) and all(len({e for _, _, e in v}) == len(v) for v in multi.values())
    check("INNO-05", "同页不同原文跨度保留为独立证据身份", distinct_ok, {str(k): len(v) for k, v in list(multi.items())[:3]})

    # ---------------- P1: requirements & conditions ----------------
    req_ids = {s["id"]: s for s in trace["requirements"]}
    check("INNO-06", "条件槽位抽取：zero-shot / recall 识别为条件需求",
          req_ids.get("condition:zero-shot", {}).get("kind") == "condition"
          and req_ids.get("condition:zero-shot", {}).get("weight") == 1.25
          and "condition:recall" in req_ids, list(req_ids))
    check("INNO-07", "问题主题槽位存在且权重 1.0",
          req_ids.get("question", {}).get("kind") == "topic" and req_ids.get("question", {}).get("weight") == 1.0, req_ids.get("question"))

    cond_hits = [x for x in big["results"] if x["requirement_scores"].get("condition:zero-shot", 0) > 0
                 or x["requirement_scores"].get("condition:recall", 0) > 0]
    cond_match_ok = bool(cond_hits) and all(
        ("zero" in x["text"].casefold() and "shot" in x["text"].casefold())
        or "recall" in x["text"].casefold() for x in cond_hits)
    check("INNO-08", "条件匹配分数>0 的候选正文确实包含对应条件词", cond_match_ok, len(cond_hits))

    cn = c.post(f"{P}/search", json={"query": "零样本设置下稠密检索的召回率表现如何？", "method": "evidence", "k": 5, "query_mode": "auto"}, headers=h).json()
    qn = cn.get("query_normalization", {})
    if llm_on:
        check("INNO-09", "配置 LLM 时中文查询经大模型规范化为英文并抽取需求槽位",
              qn.get("mode") == "llm" and qn.get("fallback") is False
              and cn["effective_query"] != cn["original_query"] and cn["effective_query"].isascii()
              and len(cn.get("evidence_trace", {}).get("requirements", [])) > 0, (qn, cn.get("evidence_trace", {}).get("requirements")))
    else:
        check("INNO-09", "无 LLM 时中文查询自动回退规则规范化",
              qn.get("mode") == "rules" and qn.get("fallback") is True and cn["effective_query"] == cn["original_query"], qn)

    budget_ok = trace["token_budget"] == 5 * 550 and trace["estimated_tokens"] <= trace["token_budget"]
    sum_tokens = sum(x["estimated_tokens"] for x in s1["results"])
    check("INNO-10", "token 预算约束生效且与返回结果一致",
          budget_ok and sum_tokens == trace["estimated_tokens"] and len(s1["results"]) <= 5,
          (trace["token_budget"], trace["estimated_tokens"], sum_tokens))

    def recompute_coverage(items):
        out = {}
        for slot in trace["requirements"]:
            out[slot["id"]] = round(max((r["requirement_scores"].get(slot["id"], 0.0) for r in items), default=0.0), 4)
        return out
    recomputed = recompute_coverage(s1["results"])
    cov_consistent = recomputed == trace["final_coverage"] and set(recomputed) == set(trace["initial_coverage"])
    check("INNO-11", "覆盖追踪字段一致：final_coverage 等于返回结果的最大需求覆盖", cov_consistent,
          (recomputed, trace["final_coverage"]))
    init_sum = sum(trace["initial_coverage"].values())
    final_sum = sum(trace["final_coverage"].values())
    results.append({"id": "INNO-11b", "desc": "覆盖选择后总覆盖变化（观测项，不作通过判据）", "status": "INFO",
                    "detail": f"initial={init_sum:.4f} final={final_sum:.4f}"})

    doc_ids = {x["document_id"] for x in big["results"]}
    check("INNO-12", "集合选择结果覆盖多篇文献", len(doc_ids) >= 2, doc_ids)

    # ---------------- P1: graph expansion ----------------
    scope = big["graph_scope"]
    check("INNO-13", "图谱扩展为探索性且范围受项目文献约束",
          scope.get("exploratory") is True and set(scope.get("document_ids", [])) <= all_doc_ids
          and (not trace["expanded"] or scope.get("edges")), (trace["expanded"], len(scope.get("edges", []))))
    paths_ok = any(scope.get("document_paths", {}).get(str(d)) or scope.get("document_paths", {}).get(d)
                   for d in scope.get("document_ids", []))
    gs_results = [x for x in big["results"] if x.get("graph_score", 0) > 0]
    check("INNO-14", "图扩展记录文档路径与图分数",
          all("graph_path" in x and "graph_score" in x for x in big["results"]) and (not scope["document_ids"] or paths_ok),
          (len(gs_results), list(scope.get("document_paths", {}))[:3]))

    # Wiki seed participates in evidence retrieval
    w = c.post(f"{P}/wiki/pages", json={"title": "INNO Wiki Anchor", "kind": "topic", "description": "创新点验证"}, headers=h).json()
    raw = c.get(f"{P}/documents/{rag_id}/pages/1", headers=h).json()["text"]
    anchor = {"document_id": rag_id, "page": 1, "char_start": 0, "char_end": min(90, len(raw)), "excerpt": raw[:90]}
    marker = f"innovmarker{rnd}"
    prop = c.post(f"{P}/wiki/evidence-proposals", json={"page_id": w["id"], "anchor": anchor, "note": marker}, headers=h).json()
    acc = c.post(f"{P}/knowledge/proposals/{prop['id']}/decision", json={"accept": True}, headers=h)
    check("INNO-23", "审核接受提案后记录证据依赖为 valid 且 Wiki 修订递增",
          acc.status_code == 200 and acc.json().get("revision", 0) >= 2, (acc.status_code, acc.text[:150]))
    wdetail = c.get(f"{P}/wiki/pages/{w['id']}", headers=h).json()
    deps = wdetail.get("evidence_dependencies", [])
    check("INNO-24", "Wiki 依赖项携带原文锚点并标记 valid",
          bool(deps) and deps[0]["status"] == "valid" and deps[0].get("anchor_id"), deps[:1])
    dep_anchor_id = deps[0]["anchor_id"] if deps else None
    pre_edges = c.get(f"{P}/graph", headers=h).json().get("edges", [])
    anchored_pre = [e for e in pre_edges if e.get("anchor_id") == dep_anchor_id]
    check("INNO-25", "审核生成的带锚点关系进入图谱", bool(anchored_pre), len(pre_edges))

    wiki_s1 = c.post(f"{P}/search", json={"query": marker, "method": "wiki", "k": 8}, headers=h).json()
    check("INNO-15", "Wiki 页面作为种子参与证据融合检索",
          any(x["id"] == w["id"] for x in wiki_s1.get("wiki_results", [])), len(wiki_s1.get("wiki_results", [])))
    ev_wiki = evidence_search(marker, k=5)
    check("INNO-16", "Wiki 命中的节点进入图谱扩展种子",
          any(x["id"] == w["id"] for x in ev_wiki.get("wiki_results", []))
          and w["node_id"] in ev_wiki["graph_scope"].get("seed_ids", []),
          (len(ev_wiki.get("wiki_results", [])), ev_wiki["graph_scope"].get("seed_ids", [])[:5]))
    edge_ok = any(x.get("graph_score", 0) > 0 or x.get("linked_anchor_id") for x in ev_wiki["results"])
    check("INNO-17", "锚点证据可提升为原文候选（linked_anchor_id/graph_score）",
          edge_ok, [(x["evidence_id"][:12], x.get("graph_score"), x.get("linked_anchor_id")) for x in ev_wiki["results"][:3]])

    # ---------------- P2: condition-aware comparison ----------------
    def cmp(left, right):
        r = c.post(f"{P}/claims/compare", json={"left": left, "right": right}, headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    base = dict(task="qa", dataset="PopQA", split="test", window="512", metric="accuracy", comparator="BM25")
    r_same = cmp(dict(base, polarity="support"), dict(base, polarity="support"))
    check("INNO-18", "条件完全一致且立场相同 → comparable/consistent",
          r_same["applicability"] == "comparable" and r_same["relation"] == "consistent", r_same.get("relation"))
    r_conf = cmp(dict(base, polarity="support"), dict(base, polarity="refute"))
    check("INNO-19", "条件一致但立场相反 → conflict",
          r_conf["applicability"] == "comparable" and r_conf["relation"] == "conflict", r_conf.get("relation"))
    r_diff = cmp(dict(base, polarity="support"), dict(base, dataset="NQ", polarity="refute"))
    check("INNO-20", "条件不同（数据集）时即使立场相反也不判冲突 → different/unknown",
          r_diff["applicability"] == "different" and r_diff["relation"] == "unknown", (r_diff.get("applicability"), r_diff.get("relation")))
    r_alias = cmp(dict(base, metric="Mean Reciprocal Rank", polarity="support"), dict(base, metric="MRR", polarity="support"))
    m = next(x for x in r_alias["conditions"] if x["field"] == "metric")
    check("INNO-21", "指标别名归一（Mean Reciprocal Rank ≡ MRR）", m["status"] == "same", m)
    r_unknown = cmp(dict(base, split="unknown", polarity="support"), dict(base, polarity="refute"))
    check("INNO-22", "未知条件字段不建立可比性 → applicability=unknown",
          any(x["field"] == "split" and x["status"] == "unknown" and x["normalized_left"] == "" for x in r_unknown["conditions"])
          and r_unknown["applicability"] == "unknown" and r_unknown["relation"] == "unknown",
          (r_unknown.get("applicability"), r_unknown.get("relation")))
    r_nopol = cmp(base, dict(base))
    check("INNO-26", "缺少立场时不推断结论关系 → relation=unknown", r_nopol["applicability"] == "comparable"
          and r_nopol["relation"] == "unknown", r_nopol.get("relation"))

    # ---------------- P3: version-aware Wiki maintenance ----------------
    rev_before = wdetail["revision"]
    del_r = c.delete(f"{P}/documents/{rag_id}", headers=h)
    w_after = c.get(f"{P}/wiki/pages/{w['id']}", headers=h).json()
    deps_after = w_after.get("evidence_dependencies", [])
    check("INNO-27", "删除源文献后依赖状态变为 stale 且 Wiki 正文与修订保留",
          del_r.status_code == 200 and deps_after and deps_after[0]["status"] == "stale"
          and marker in w_after.get("markdown", "") and w_after["revision"] >= rev_before,
          (del_r.status_code, deps_after[:1], w_after.get("revision")))
    hist = c.get(f"{P}/wiki/pages/{w['id']}/revisions", headers=h).json()
    check("INNO-28", "依赖失效后 Wiki 修订历史完整保留", len(hist) >= 2, len(hist))
    wiki_s2 = c.post(f"{P}/search", json={"query": marker, "method": "wiki", "k": 8}, headers=h).json()
    check("INNO-29", "失效依赖内容退出 Wiki 检索", not any(x["id"] == w["id"] for x in wiki_s2.get("wiki_results", [])),
          [x["id"] for x in wiki_s2.get("wiki_results", [])][:3])
    post_edges = c.get(f"{P}/graph", headers=h).json().get("edges", [])
    check("INNO-30", "失效锚点关系退出图谱检索", not any(e.get("anchor_id") == dep_anchor_id for e in post_edges),
          [e.get("id") for e in post_edges if e.get("anchor_id") == dep_anchor_id])
    cur = c.get(f"{P}/wiki/pages/{w['id']}", headers=h).json()
    edit = c.patch(f"{P}/wiki/pages/{w['id']}", json={"title": cur["title"], "markdown": cur["markdown"] + "\n\nmanual edit after stale",
                                                     "base_revision": cur["revision"]}, headers=h)
    check("INNO-31", "依赖失效后 Wiki 仍可手工编辑生成新修订", edit.status_code == 200 and edit.json().get("revision", 0) > cur["revision"],
          (edit.status_code, edit.text[:150]))

    c.delete(P, headers=h)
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
