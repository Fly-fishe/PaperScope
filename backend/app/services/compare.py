"""M4 multi-paper claim comparison and conflict grading."""

from __future__ import annotations

from itertools import combinations
import re
import sqlite3
import time

from .. import db
from ..algorithms import stance, conditions as condition_rules
from ..algorithms.confidence import source_quality
from ..algorithms.query import entities
from ..paperqa_adapter import ModelUnavailable, llm
from . import citations
from .answer import Scorer, _evidence_record, sentence_candidates
from .retrieval import Options, retrieve

METRIC = re.compile(r"\b(accuracy|recall@?\d*|top-\d+|exact match|EM|F1|nDCG@?\d*|MRR@?\d*|perplexity|BLEU|ROUGE[-\w]*|"
                    r"latency|throughput|index size)\b|\d+(?:\.\d+)?\s?%", re.I)
CONDITION_PHRASE = re.compile(r"\b(?:when|if|under|unless|only (?:when|if|for|on)|for)\b[^,.;]{3,60}", re.I)


def _pair_relation(a: str, b: str) -> str:
    groups = {"support": "pro", "partial_support": "pro", "refute": "con", "conditional_refute": "con"}
    ga, gb = groups.get(a), groups.get(b)
    if not ga or not gb:
        return "unrelated" if "insufficient" in (a, b) else "neutral"
    if ga == gb:
        return "consistent"
    return "conditional_conflict" if "conditional_refute" in (a, b) or "partial_support" in (a, b) else "conflict"


def compare(conn: sqlite3.Connection, project_id: int, claim: str, document_ids: list[int],
            engine: str = "rules") -> dict:
    started = time.perf_counter()
    documents = {d["id"]: d for d in db.rows(
        conn, f"SELECT * FROM documents WHERE project_id = ? AND id IN ({','.join('?' * len(document_ids))}) "
              f"AND deleted_at IS NULL AND status = 'indexed'", (project_id, *document_ids))}
    warnings, papers = [], []
    for document_id in document_ids:
        document = documents.get(document_id)
        if not document:
            warnings.append(f"Document {document_id} is not indexed in this project and was skipped.")
            continue
        retrieval = retrieve(conn, project_id, claim, Options(k=6, document_ids=[document_id]))
        scorer = Scorer(conn, project_id, retrieval["strategy"], claim)
        candidates = sentence_candidates(retrieval["results"], scorer)
        # Prefer an evaluative sentence among the most relevant few; a pure method description rarely takes a side.
        best = max(candidates[:5], key=lambda c: c["relevance"] + 0.08 * min(2, stance.cue_count(c["excerpt"])),
                   default=None)
        relevance = best["relevance"] if best else 0.0
        result = stance.classify(claim, best["excerpt"] if best else "", relevance)
        classifier = "rules"
        structured_conditions = {}
        if engine == "llm" and best and result["label"] != "insufficient":
            try:
                response = llm.stance(claim, document["title"], best["excerpt"])
                if response.get("label") in stance.LABELS[:5]:
                    result = {**result, "label": response["label"], "reason": response.get("reason", ""), "rule_label": result["label"]}
                    classifier = "llm"
                    fields = response.get("conditions", {})
                    if isinstance(fields, dict):
                        structured_conditions = {k:str(v)[:200] for k,v in fields.items() if k in condition_rules.FIELDS+condition_rules.OPTIONAL and isinstance(v,(str,int,float))}
            except ModelUnavailable as error:
                warnings.append(error.message)
        evidence = None
        if best:
            evidence = _evidence_record(best, 1, documents, "comparison")
            evidence["verified"] = citations.verify(document, evidence)["verified"]
        excerpt = best["excerpt"] if best else ""
        papers.append({
            "document_id": document_id, "title": document["title"], "year": document["year"],
            "label": result["label"], "label_zh": stance.LABEL_ZH[result["label"]], "strength": result["strength"],
            "relevance": round(relevance, 3), "quality": source_quality(document), "cues": result["cues"],
            "reason": result["reason"], "classifier": classifier, "claim_text": excerpt,
            "objects": entities(excerpt)[:6], "conditions": [m.group(0).strip() for m in CONDITION_PHRASE.finditer(excerpt)][:3],
            "metrics": list(dict.fromkeys(m.group(0) for m in METRIC.finditer(excerpt)))[:5], "evidence": evidence,
            "structured_conditions":structured_conditions,
        })
    conflict = stance.grade(papers)
    pairs = [{"a": a["document_id"], "b": b["document_id"], "relation": _pair_relation(a["label"], b["label"])}
             for a, b in combinations(papers, 2)]
    if engine == "llm":
        papers_by_id = {p["document_id"]:p for p in papers}
        for pair in pairs:
            if pair["relation"] not in {"conflict","conditional_conflict"}:
                continue
            a,b = papers_by_id[pair["a"]],papers_by_id[pair["b"]]
            applicability = condition_rules.compare(a["structured_conditions"],b["structured_conditions"])
            pair["condition_comparison"] = applicability
            if applicability["applicability"] != "comparable":
                pair["relation"] = "condition_different" if applicability["applicability"]=="different" else "condition_unknown"
        if conflict["level"] in {"mild","moderate","high"} and not any(p["relation"] in {"conflict","conditional_conflict"} for p in pairs):
            conflict = {**conflict,"level":"insufficient","label":stance.LEVEL_ZH["insufficient"],"basis":{**conflict["basis"],"rule":"Opposing labels exist, but explicit comparable experiment conditions are not established."}}
    distribution = {label: sum(p["label"] == label for p in papers) for label in stance.LABELS}
    cited = [p for p in papers if p["evidence"]]
    report_completeness = round(sum(p["evidence"]["verified"] for p in cited) / len(cited), 3) if cited else 0.0
    result = {"claim": claim, "papers": papers, "pairs": pairs, "distribution": distribution, "conflict": conflict,
              "citation_completeness": report_completeness, "warnings": warnings,
              "config": {"engine": engine, "min_relevance": 0.3, "retrieval": "dynamic fusion, per document"},
              "elapsed_ms": round((time.perf_counter() - started) * 1000)}
    result["report"] = report_markdown(result)
    return result


def report_markdown(result: dict) -> str:
    lines = ["# 观点比较报告", "", f"**研究主张：** {result['claim']}", "",
             f"**争议等级：** {result['conflict']['label']}（{result['conflict']['level']}）", "",
             f"判定依据：支持权重 {result['conflict']['basis']['support_weight']}，反驳权重 "
             f"{result['conflict']['basis']['oppose_weight']}；{result['conflict']['basis'].get('rule', '')}", "",
             "| 论文 | 年份 | 关系 | 相关度 | 关键条件 | 证据 |", "| --- | --- | --- | --- | --- | --- |"]
    for i, paper in enumerate(result["papers"], 1):
        evidence = paper["evidence"]
        where = f"p.{evidence['page']} [{i}]" if evidence else "—"
        lines.append(f"| {paper['title']} | {paper['year'] or '—'} | {paper['label_zh']} | {paper['relevance']} | "
                     f"{'; '.join(paper['conditions']) or '—'} | {where} |")
    lines += ["", "## 原文证据", ""]
    for i, paper in enumerate(result["papers"], 1):
        if paper["evidence"]:
            mark = "已核验" if paper["evidence"]["verified"] else "未通过核验"
            lines.append(f"[{i}] {paper['title']}, p.{paper['evidence']['page']}（{mark}）：“{paper['claim_text']}”")
    lines += ["", "> 关系标签由规则分类器根据相关度、极性词、条件词与限定词给出，需人工复核原文。"]
    return "\n".join(lines)
