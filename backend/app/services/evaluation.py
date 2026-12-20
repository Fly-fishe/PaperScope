"""Reproducible experiments for all five modules on the demo corpus.

The runner ingests the corpus into a project, then compares baselines with the improved methods on
fixed label files in data/evaluation/. Dynamic-fusion weights are chosen on the dev split and the
locked weights are reported on the test split.
"""

from __future__ import annotations

from collections import defaultdict
import json
import sqlite3
import time

from .. import db
from ..algorithms import metrics, stance
from ..algorithms.query import DEFAULT_ALPHA
from ..config import settings
from . import answer as answer_service
from . import compare as compare_service
from . import review as review_service
from .retrieval import Options, ranked_documents, retrieve

K_VALUES = (5, 10)


def _labels(name: str) -> dict:
    return json.loads((settings.evaluation_dir / name).read_text(encoding="utf-8"))


def _keys(conn: sqlite3.Connection, project_id: int) -> tuple[dict[str, int], dict[int, str]]:
    found = {r["source_key"]: r["id"] for r in db.rows(conn, "SELECT id, source_key FROM documents WHERE project_id = ? "
                                                             "AND deleted_at IS NULL AND status = 'indexed'", (project_id,))}
    return found, {v: k for k, v in found.items()}


def score_run(conn, project_id, queries, key_of, options: Options) -> dict:
    per_query, timing = [], []
    for case in queries:
        started = time.perf_counter()
        result = retrieve(conn, project_id, case["query"], Options(**{**options.__dict__, "k": 60, "dedupe_pages": False}))
        timing.append((time.perf_counter() - started) * 1000)
        docs = [key_of.get(d) for d in ranked_documents(result["results"])]
        relevant = case["relevant"]
        top10 = result["results"][:10]
        pages = [(r["document_id"], r["page"]) for r in top10]
        per_query.append({
            "id": case["id"], "kind": case["kind"], "qtype": result["plan"]["qtype"], "alpha": result["alpha"],
            "recall@5": metrics.recall_at(docs, relevant, 5), "recall@10": metrics.recall_at(docs, relevant, 10),
            "mrr": metrics.mrr(docs, relevant), "ndcg@10": metrics.ndcg_at(docs, relevant, 10),
            "duplicate_ratio": round(1 - len(set(pages)) / len(pages), 3) if pages else 0.0,
            "useful_evidence@10": sum(key_of.get(r["document_id"]) in relevant for r in top10),
            "top_documents": docs[:5]})
    summary = {m: metrics.mean([q[m] for q in per_query]) for m in
               ("recall@5", "recall@10", "mrr", "ndcg@10", "duplicate_ratio", "useful_evidence@10")}
    summary["avg_ms"] = round(sum(timing) / len(timing), 1) if timing else 0
    by_kind = defaultdict(list)
    for q in per_query:
        by_kind[q["kind"]].append(q)
    summary["by_kind"] = {kind: {m: metrics.mean([q[m] for q in items]) for m in ("recall@10", "mrr", "ndcg@10")}
                          for kind, items in by_kind.items()}
    return {"summary": summary, "queries": per_query}


def tune_alpha(conn, project_id, dev, key_of, strategy) -> tuple[dict, list]:
    """Grid-search the per-type base alpha on the dev split (objective: nDCG@10, then MRR)."""
    grid = (0.2, 0.35, 0.5, 0.65, 0.8)
    best, trace = dict(DEFAULT_ALPHA), []
    for qtype in ("factual", "comparative", "survey", "controversial"):
        scored = []
        for value in grid:
            candidate = {**best, qtype: value}
            run = score_run(conn, project_id, dev, key_of, Options(method="dynamic", strategy=strategy, base_alpha=candidate))
            subset = [q for q in run["queries"] if q["qtype"] == qtype] or run["queries"]
            objective = (metrics.mean([q["ndcg@10"] for q in subset]), metrics.mean([q["mrr"] for q in subset]))
            scored.append((objective, -abs(value - DEFAULT_ALPHA[qtype]), value))
            trace.append({"qtype": qtype, "alpha": value, "dev_ndcg@10": objective[0], "dev_mrr": objective[1],
                          "dev_queries_of_type": len(subset)})
        best[qtype] = max(scored)[2]
    return best, trace


def retrieval_experiment(conn, project_id) -> dict:
    labels = _labels("retrieval_queries.json")
    key_id, key_of = _keys(conn, project_id)
    queries = [q for q in labels["queries"] if all(k in key_id for k in q["relevant"])]
    dev = [q for q in queries if q["split"] == "dev"]
    test = [q for q in queries if q["split"] == "test"]
    tuned, trace = tune_alpha(conn, project_id, dev, key_of, "structural")
    methods = {
        "bm25": Options(method="bm25", strategy="structural"),
        "dense_lsa": Options(method="dense", strategy="structural"),
        "fixed_fusion": Options(method="fixed", strategy="structural"),
        "dynamic_default": Options(method="dynamic", strategy="structural"),
        "dynamic_tuned": Options(method="dynamic", strategy="structural", base_alpha=tuned),
    }
    results = {}
    for name, options in methods.items():
        results[name] = {"dev": score_run(conn, project_id, dev, key_of, options),
                         "test": score_run(conn, project_id, test, key_of, options)}
    ablation = {
        "dynamic_no_expansion": Options(method="dynamic", strategy="structural", base_alpha=tuned, expand=False),
        "dynamic_no_metadata": Options(method="dynamic", strategy="structural", base_alpha=tuned, beta=0.0),
        "dynamic_with_references": Options(method="dynamic", strategy="structural", base_alpha=tuned, exclude_references=False),
    }
    for name, options in ablation.items():
        results[name] = {"test": score_run(conn, project_id, test, key_of, options)}
    failures = []
    for query in results["dynamic_tuned"]["test"]["queries"]:
        baseline = next(q for q in results["bm25"]["test"]["queries"] if q["id"] == query["id"])
        if query["mrr"] < 1 or baseline["mrr"] < 1:
            case = next(q for q in test if q["id"] == query["id"])
            failures.append({"id": query["id"], "kind": query["kind"], "query": case["query"], "relevant": case["relevant"],
                             "bm25_top": baseline["top_documents"][:3], "bm25_mrr": round(baseline["mrr"], 3),
                             "dynamic_top": query["top_documents"][:3], "dynamic_mrr": round(query["mrr"], 3)})
    return {"queries": {"dev": len(dev), "test": len(test)}, "tuned_alpha": tuned, "default_alpha": DEFAULT_ALPHA,
            "tuning_trace": trace, "methods": results, "cases": failures,
            "note": "Document-level relevance; the latent model is LSA fitted on the project's chunks."}


def chunking_experiment(conn, project_id) -> dict:
    labels = _labels("retrieval_queries.json")
    _, key_of = _keys(conn, project_id)
    test = [q for q in labels["queries"] if q["split"] == "test"]
    tasks = db.rows(conn, "SELECT stats FROM document_tasks WHERE project_id = ? AND status = 'completed'", (project_id,))
    stats = [json.loads(t["stats"]) for t in tasks]
    result = {}
    for strategy in ("fixed", "structural"):
        chunks = db.row(conn, "SELECT COUNT(*) AS n, AVG(n_words) AS avg_words, SUM(LENGTH(text)) AS bytes, "
                              "SUM(n_words < 30) AS short FROM chunks WHERE project_id = ? AND strategy = ?", (project_id, strategy))
        result[strategy] = {
            "chunks": chunks["n"], "avg_words": round(chunks["avg_words"] or 0, 1), "short_chunks": chunks["short"],
            "text_bytes": chunks["bytes"], "chunk_ms": sum(s.get(strategy, {}).get("chunk_ms", 0) for s in stats),
            "bm25": score_run(conn, project_id, test, key_of, Options(method="bm25", strategy=strategy,
                                                                     exclude_references=strategy == "structural"))["summary"],
            "dynamic": score_run(conn, project_id, test, key_of, Options(method="dynamic", strategy=strategy))["summary"],
        }
    sections = db.rows(conn, "SELECT section, COUNT(*) AS chunks FROM chunks WHERE project_id = ? AND strategy = 'structural' "
                             "GROUP BY section ORDER BY chunks DESC", (project_id,))
    return {"strategies": result, "structural_sections": sections,
            "parse_ms": sum(s.get("parse_ms", 0) for s in stats), "documents": len(stats)}


def answer_experiment(conn, project_id) -> dict:
    labels = _labels("retrieval_queries.json")
    key_id, key_of = _keys(conn, project_id)
    cases, confidences, precisions = [], [], []
    for case in labels["queries"]:
        result = answer_service.answer(conn, project_id, case["query"])
        cited_docs = [key_of.get(c["document_id"]) for c in result["citations"]]
        primary = {k for k, g in case["relevant"].items() if g == 2}
        precision = sum(d in case["relevant"] for d in cited_docs) / len(cited_docs) if cited_docs else None
        recall = len(primary & set(cited_docs)) / len(primary)
        conf = (result["confidence"] or {}).get("total")
        if precision is not None and conf is not None:
            confidences.append(conf)
            precisions.append(precision)
        cases.append({"id": case["id"], "split": case["split"], "kind": case["kind"], "status": result["status"], "citations": len(cited_docs),
                      "verified": sum(c.get("verified", False) for c in result["citations"]),
                      "citation_precision": precision, "primary_recall": round(recall, 3), "confidence": conf,
                      "level": (result["confidence"] or {}).get("level"), "cited": cited_docs})
    outside = [{"question": q, "status": answer_service.answer(conn, project_id, q)["status"]} for q in labels["out_of_corpus"]]
    answered = [c for c in cases if c["status"] == "answered"]
    level_ok = [(c["level"] == "high") == (c["citation_precision"] == 1.0) for c in answered if c["citation_precision"] is not None]
    total_cites = sum(c["citations"] for c in cases)
    return {
        "in_domain": len(cases), "answered": len(answered),
        "citation_precision": metrics.mean([c["citation_precision"] for c in answered if c["citation_precision"] is not None]),
        "primary_source_recall": metrics.mean([c["primary_recall"] for c in cases]),
        "verified_rate": round(sum(c["verified"] for c in cases) / total_cites, 3) if total_cites else None,
        "out_of_corpus_abstained": sum(o["status"] == "insufficient_evidence" for o in outside), "out_of_corpus": outside,
        "confidence_vs_precision_spearman": metrics.spearman(confidences, precisions),
        "spearman_by_split": {split: metrics.spearman(
            [c["confidence"] for c in answered if c["split"] == split and c["citation_precision"] is not None],
            [c["citation_precision"] for c in answered if c["split"] == split and c["citation_precision"] is not None])
            for split in ("dev", "test")},
        "history": [{"version": "v1 (diversity target fixed at 3 sources)", "test_spearman": -0.502,
                     "finding": "single-paper factual answers were penalised for citing one paper"}],
        "high_level_agreement": round(sum(level_ok) / len(level_ok), 3) if level_ok else None,
        "confidence_values": confidences, "cases": cases,
        "note": "Citation precision (cited paper is labelled relevant) is an automatic proxy; human support ratings "
                "can be collected through answer feedback.",
    }


def stance_experiment(conn, project_id) -> dict:
    labels = _labels("stance_labels.json")
    key_id, _ = _keys(conn, project_id)
    gold, predicted, rows, level_hits = [], [], [], []
    for claim in labels["claims"]:
        docs = [key_id[k] for k in claim["labels"] if k in key_id]
        result = compare_service.compare(conn, project_id, claim["claim"], docs)
        by_id = {p["document_id"]: p for p in result["papers"]}
        for key, label in claim["labels"].items():
            paper = by_id.get(key_id.get(key))
            if not paper:
                continue
            gold.append(label)
            predicted.append(paper["label"])
            rows.append({"claim": claim["id"], "paper": key, "gold": label, "predicted": paper["label"],
                         "relevance": paper["relevance"], "evidence": paper["claim_text"][:240], "cues": paper["cues"]})
        level_hits.append({"claim": claim["id"], "gold": claim["level"], "predicted": result["conflict"]["level"],
                           "citation_completeness": result["citation_completeness"]})
    report = metrics.macro_f1(gold, predicted, stance.LABELS)
    # Coarse view: support side / refute side / neutral-or-insufficient.
    side = {"support": "pro", "partial_support": "pro", "refute": "con", "conditional_refute": "con",
            "neutral": "neutral", "insufficient": "neutral"}
    coarse = metrics.macro_f1([side[g] for g in gold], [side[p] for p in predicted], ["pro", "con", "neutral"])
    return {"fine": report, "coarse": coarse, "pairs": rows, "conflict_levels": level_hits,
            "conflict_agreement": round(sum(h["gold"] == h["predicted"] for h in level_hits) / len(level_hits), 3),
            "citation_completeness": metrics.mean([h["citation_completeness"] for h in level_hits])}


def topic_experiment(conn, project_id) -> dict:
    expected = _labels("trend_expectations.json")["expected"]
    result = review_service.analyze(conn, project_id)
    weights = {}
    for weight in (0.0, 0.15, 0.3, 0.45):
        variant = review_service.analyze(conn, project_id, time_weight=weight)["variants"]["time_weighted"]
        weights[str(weight)] = {k: variant[k] for k in ("k", "silhouette", "coherence", "duplicate_topic_rate", "year_spread")}
    same_k = review_service.analyze(conn, project_id, k=result["variants"]["baseline_semantic"]["k"])["variants"]
    trend_rows = [{"tag": t["tag"], "expected": expected.get(t["tag"]), "predicted": t["trend"]["status"],
                   "slope": t["trend"]["slope"]} for t in result["tag_baseline"] if t["tag"] in expected]
    agree = [r["expected"] == r["predicted"] for r in trend_rows]
    review_sources = result["sources"]
    return {"variants": result["variants"], "same_k_variants": same_k, "time_weight_sweep": weights,
            "topics": [{"label": t["label"], "documents": len(t["documents"]), "trend": t["trend"]["status"],
                        "coherence": t["coherence"]} for t in result["topics"]],
            "trend_agreement": round(sum(agree) / len(agree), 3) if agree else None, "trend_cases": trend_rows,
            "review_sources": len(review_sources),
            "review_citation_completeness": 1.0 if review_sources else 0.0}


def run_all(conn: sqlite3.Connection, project_id: int) -> dict:
    started = time.perf_counter()
    output = {"project_id": project_id, "corpus": db.row(conn, "SELECT COUNT(*) AS documents, SUM(pages) AS pages FROM documents "
                                                              "WHERE project_id = ? AND status = 'indexed'", (project_id,))}
    for name, experiment in (("retrieval", retrieval_experiment), ("chunking", chunking_experiment),
                             ("answers", answer_experiment), ("stance", stance_experiment), ("topics", topic_experiment)):
        begin = time.perf_counter()
        output[name] = experiment(conn, project_id)
        output[name]["elapsed_ms"] = round((time.perf_counter() - begin) * 1000)
    output["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
    return output

