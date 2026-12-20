"""M5 topic clustering, trend analysis and a structured, cited review draft."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
import json
import re
import sqlite3
import time

import numpy as np

from .. import db
from ..algorithms import topics
from ..algorithms.metrics import silhouette
from ..algorithms.text import sentences, stems, terms
from .ingest import vector_model
from .retrieval import project_strategy

CONCLUSION = re.compile(r"\b(we (?:show|find|found|demonstrate|observe|propose|introduce|present)|results (?:show|suggest|indicate)|"
                        r"our (?:experiments|results|analysis)|significantly|outperform\w*)\b", re.I)
LIMITATION = re.compile(r"\b(limitation\w*|future work|remains? (?:an open|unclear|challenging)|we leave|"
                        r"does not|cannot|fail\w*|struggl\w*|costly|expensive)\b", re.I)
OPEN = re.compile(r"\b(future work|future research|open question|we leave|remains? (?:an open|unclear)|further (?:study|investigation))\b", re.I)


class ReviewError(Exception):
    pass


def _documents(conn: sqlite3.Connection, project_id: int, year_from: int | None, year_to: int | None) -> list[dict]:
    found = db.rows(conn, "SELECT * FROM documents WHERE project_id = ? AND status = 'indexed' AND deleted_at IS NULL "
                          "ORDER BY year, id", (project_id,))
    return [d for d in found if (year_from is None or (d["year"] or 0) >= year_from)
            and (year_to is None or (d["year"] or 9999) <= year_to)]


def document_vectors(conn: sqlite3.Connection, project_id: int, strategy: str, document_ids: list[int]) -> np.ndarray:
    model = vector_model(project_id, strategy)
    if model is None:
        raise ReviewError("The project needs at least three indexed passages before topics can be computed.")
    sections = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT id, document_id, section FROM chunks WHERE project_id = ? AND strategy = ?", (project_id, strategy))}
    vectors = []
    for document_id in document_ids:
        mask = np.array([sections.get(int(c), (None, None))[0] == document_id
                         and sections[int(c)][1] not in {"references", "appendix"} for c in model.chunk_ids])
        vectors.append(model.chunk_vectors[mask].mean(axis=0) if mask.any() else np.zeros(model.dims))
    return np.array(vectors)


def _cluster(vectors, years, weight, tau, k):
    similarity = topics.similarity_matrix(vectors, years, weight, tau)
    if k:
        labels = topics.agglomerative(similarity, min(k, len(vectors)))
        return k, labels, []
    return topics.choose_k(vectors, similarity)


def _texts(conn, project_id, strategy, document_ids):
    texts = defaultdict(list)
    for document_id, text in conn.execute(
            f"SELECT document_id, text FROM chunks WHERE project_id = ? AND strategy = ? AND section IN "
            f"('abstract', 'introduction', 'conclusion', 'method', 'results', 'body') AND document_id IN "
            f"({','.join('?' * len(document_ids))})", (project_id, strategy, *document_ids)):
        texts[document_id].append(text)
    return {d: " ".join(t) for d, t in texts.items()}


def _summarize(labels, docs, texts, vectors):
    clusters = defaultdict(list)
    for index, label in enumerate(labels):
        clusters[label].append(index)
    words = topics.keywords({c: " ".join(texts.get(docs[i]["id"], "") for i in members) for c, members in clusters.items()})
    doc_terms = [terms(texts.get(d["id"], "")) for d in docs]
    topic_list = []
    for cluster, members in sorted(clusters.items()):
        centroid = vectors[members].mean(axis=0)
        order = sorted(members, key=lambda i: -float(vectors[i] @ centroid / max(1e-9, np.linalg.norm(vectors[i]) * np.linalg.norm(centroid))))
        topic_list.append({"id": cluster, "keywords": words[cluster], "label": " / ".join(words[cluster][:3]) or f"Topic {cluster + 1}",
                           "documents": [{"id": docs[i]["id"], "title": docs[i]["title"], "year": docs[i]["year"]} for i in order],
                           "representatives": [docs[i]["id"] for i in order[:2]],
                           "coherence": topics.coherence(words[cluster][:5], doc_terms)})
    duplicated = sum(len(set(a["keywords"]) & set(b["keywords"])) / max(1, len(set(a["keywords"]) | set(b["keywords"]))) > 0.3
                     for a, b in combinations(topic_list, 2))
    pairs = max(1, len(topic_list) * (len(topic_list) - 1) // 2)
    return topic_list, round(duplicated / pairs, 3)


def analyze(conn: sqlite3.Connection, project_id: int, year_from: int | None = None, year_to: int | None = None,
            time_weight: float = 0.3, tau: float = 2.0, k: int | None = None) -> dict:
    started = time.perf_counter()
    docs = _documents(conn, project_id, year_from, year_to)
    if len(docs) < 3:
        raise ReviewError("At least three indexed documents are needed in the selected time range.")
    strategy = project_strategy(conn, project_id)
    vectors = document_vectors(conn, project_id, strategy, [d["id"] for d in docs])
    years = [d["year"] for d in docs]
    texts = _texts(conn, project_id, strategy, [d["id"] for d in docs])
    variants = {}
    for name, weight in (("baseline_semantic", 0.0), ("time_weighted", time_weight)):
        chosen_k, labels, tried = _cluster(vectors, years, weight, tau, k)
        topic_list, dup = _summarize(labels, docs, texts, vectors)
        coherent = [t["coherence"] for t in topic_list if t["coherence"] is not None]
        spreads = [float(np.std([d["year"] for d in t["documents"] if d["year"]])) for t in topic_list
                   if any(d["year"] for d in t["documents"])]
        variants[name] = {"k": chosen_k, "labels": labels, "k_search": tried, "topics": topic_list,
                          "silhouette": silhouette(vectors, labels), "coherence": round(sum(coherent) / len(coherent), 4) if coherent else None,
                          "duplicate_topic_rate": dup, "year_spread": round(sum(spreads) / len(spreads), 3) if spreads else None}
    corpus_by_year = dict(sorted(Counter(y for y in years if y).items()))
    chosen = variants["time_weighted"]
    for topic in chosen["topics"]:
        by_year = Counter(d["year"] for d in topic["documents"] if d["year"])
        topic["by_year"] = {y: by_year.get(y, 0) for y in corpus_by_year}
        topic["trend"] = topics.trend(by_year, corpus_by_year)
    tag_counts = defaultdict(Counter)
    for d in docs:
        for tag in set(json.loads(d["tags"] or "[]")):
            tag_counts[tag][d["year"]] += 1
    tag_baseline = [{"tag": tag, "by_year": {y: c.get(y, 0) for y in corpus_by_year},
                     "trend": topics.trend(c, corpus_by_year)} for tag, c in sorted(tag_counts.items())]
    missing_year = [d["title"] for d in docs if not d["year"]]
    warnings = [f"{len(missing_year)} document(s) without a year are excluded from yearly counts."] if missing_year else []
    if len(docs) < 10:
        warnings.append("Small sample: trend labels describe this collection only, not the research field.")
    result = {"documents": len(docs), "corpus_by_year": corpus_by_year, "strategy": strategy,
              "params": {"year_from": year_from, "year_to": year_to, "time_weight": time_weight, "tau": tau, "k": k},
              "variants": {n: {key: v[key] for key in ("k", "k_search", "silhouette", "coherence", "duplicate_topic_rate", "year_spread")}
                           for n, v in variants.items()},
              "topics": chosen["topics"], "baseline_topics": variants["baseline_semantic"]["topics"],
              "tag_baseline": tag_baseline, "warnings": warnings,
              "elapsed_ms": round((time.perf_counter() - started) * 1000)}
    result["draft"], result["sources"] = draft(conn, project_id, strategy, docs, result)
    return result


def _best_sentence(conn, strategy, document_id, pattern, sections, query_stems: set[str]) -> dict | None:
    best, best_score = None, 0.0
    for chunk in conn.execute(
            f"SELECT id, page, char_start, text, section FROM chunks WHERE document_id = ? AND strategy = ? "
            f"AND section IN ({','.join('?' * len(sections))}) ORDER BY page, chunk_no", (document_id, strategy, *sections)):
        for start, end, sentence in sentences(chunk["text"]):
            n = len(sentence.split())
            if not 10 <= n <= 60 or (pattern and not pattern.search(sentence)):
                continue
            score = len(query_stems & set(stems(sentence))) + (1 if chunk["section"] == "abstract" else 0)
            if best is None or score > best_score:
                best, best_score = {"page": chunk["page"], "char_start": chunk["char_start"] + start,
                                    "char_end": chunk["char_start"] + end, "excerpt": sentence}, score
    return best


def draft(conn, project_id, strategy, docs, result) -> tuple[str, list[dict]]:
    sources: list[dict] = []
    by_id = {d["id"]: d for d in docs}

    def cite(document_id: int, found: dict) -> str:
        sources.append({"marker": len(sources) + 1, "document_id": document_id, "title": by_id[document_id]["title"],
                        "year": by_id[document_id]["year"], **found})
        return f"[{len(sources)}]"

    years = list(result["corpus_by_year"])
    lines = ["# 研究综述草稿", "",
             f"> 由系统基于 {result['documents']} 篇文献"
             f"（{years[0]}–{years[-1]}）自动抽取生成，句子均为原文摘录并附出处，请编辑后使用。" if years else "", "",
             "## 1. 研究背景", ""]
    for topic in result["topics"][:3]:
        doc = topic["representatives"][0]
        found = _best_sentence(conn, strategy, doc, None, ("abstract", "introduction"), set(stems(" ".join(topic["keywords"]))))
        if found:
            lines.append(f"- {found['excerpt']} {cite(doc, found)}")
    lines += ["", "## 2. 研究主题", ""]
    status_zh = {"emerging": "新兴", "stable": "稳定", "declining": "衰减", "insufficient": "证据不足"}
    for topic in result["topics"]:
        lines.append(f"### {topic['label']}（{status_zh[topic['trend']['status']]}，{len(topic['documents'])} 篇）")
        lines.append("")
        lines.append("关键词：" + "、".join(topic["keywords"]))
        lines.append("")
        for doc in topic["representatives"]:
            found = _best_sentence(conn, strategy, doc, CONCLUSION, ("abstract", "introduction", "conclusion"),
                                   set(stems(" ".join(topic["keywords"]))))
            if found:
                lines.append(f"- {by_id[doc]['title']}（{by_id[doc]['year']}）：{found['excerpt']} {cite(doc, found)}")
        lines.append("")
    for heading, pattern, sections, limit in (
            ("## 3. 主要结论", CONCLUSION, ("conclusion",), 5),
            ("## 4. 局限", LIMITATION, ("limitations", "conclusion", "results"), 4),
            ("## 5. 待研究问题", OPEN, ("conclusion", "limitations", "results", "body"), 4)):
        lines += [heading, ""]
        count = 0
        for doc in docs:
            found = _best_sentence(conn, strategy, doc["id"], pattern, sections, set())
            if found:
                lines.append(f"- {found['excerpt']} {cite(doc['id'], found)}")
                count += 1
            if count == limit:
                break
        if count == 0:
            lines.append("- （未在文献中找到相应表述，请人工补充。）")
        lines.append("")
    lines += ["## 参考来源", ""]
    for s in sources:
        lines.append(f"[{s['marker']}] {s['title']} ({s['year']}), p.{s['page']}")
    return "\n".join(line for line in lines), sources
