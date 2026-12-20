from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from library import (
    ROOT, SENTENCE_BREAK, build_index, citation, connect, manifest, search, source_page, terms,
    verify_citation,
)


def indexed_papers(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT id FROM documents")}


def answer(conn: sqlite3.Connection, question: str, limit: int = 5) -> dict:
    hits = search(conn, question, limit)
    query_terms = terms(question)
    candidates = []
    for rank, hit in enumerate(hits):
        source = source_page(conn, hit["doc_id"], hit["page"])
        for sentence in SENTENCE_BREAK.split(source["text"]):
            if not 9 <= len(sentence.split()) <= 100:
                continue
            matches = query_terms & terms(sentence)
            if len(matches) < min(2, len(query_terms)) or len(matches) / len(query_terms) < 0.40:
                continue
            candidates.append((len(matches), rank, sentence, source, matches))
    if not candidates:
        return {"status": "insufficient_evidence", "question": question, "citations": [],
                "reason": "No retrieved sentence met the lexical coverage threshold."}
    matches, rank, sentence, source, matched_terms = max(candidates, key=lambda row: (row[0], -row[1]))
    return {"status": "excerpt_found", "question": question, "mode": "extractive_baseline",
            "answer": sentence + " [1]", "matched_query_terms": sorted(matched_terms),
            "lexical_coverage": round(matches / len(query_terms), 3), "retrieved_page_rank": rank + 1,
            "citations": [citation(source, sentence)]}


def compare(conn: sqlite3.Connection, papers_dir: Path) -> dict:
    pairs = json.loads((ROOT / "data/claim_pairs.json").read_text(encoding="utf-8"))
    available = indexed_papers(conn)
    comparisons = []
    for pair in pairs:
        if any(claim["doc_id"] not in available for claim in pair["claims"]):
            continue
        evidence = [citation(source_page(conn, claim["doc_id"], claim["page"]), claim["excerpt"])
                    for claim in pair["claims"]]
        comparisons.append({
            **{key: value for key, value in pair.items() if key != "claims"},
            "evidence": [{**ref, "verified_against_pdf": verify_citation(papers_dir, ref)} for ref in evidence],
        })
    return {"mode": "curated_comparison_examples", "comparisons": comparisons}


def trends(conn: sqlite3.Connection) -> dict:
    available = indexed_papers(conn)
    entries = [item for item in manifest() if item["id"] in available]
    years = Counter(item["year"] for item in entries)
    counts = defaultdict(Counter)
    sources = defaultdict(list)
    for item in entries:
        for topic in set(item["topics"]):
            counts[topic][item["year"]] += 1
            sources[topic].append({key: item[key] for key in ("id", "year", "url")})
    topics = [{
        "topic": topic,
        "by_year": [{"year": year, "papers": by_year[year], "corpus_papers": years[year],
                     "sample_share": round(by_year[year] / years[year], 3)} for year in sorted(years)],
        "sources": sources[topic],
    } for topic, by_year in sorted(counts.items())]
    return {"mode": "manifest_tag_counts", "papers_counted": len(entries),
            "excluded_without_manifest": sorted(available - {item["id"] for item in entries}),
            "corpus_by_year": dict(sorted(years.items())), "topics": topics,
            "scope": "Counts and shares refer only to the selected demonstration corpus."}


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def demo(papers_dir: Path, output_dir: Path) -> dict:
    index = output_dir / "library.sqlite3"
    ingestion = build_index(papers_dir, index)
    fixtures = json.loads((ROOT / "data/queries.json").read_text(encoding="utf-8"))
    diagnostics = json.loads((ROOT / "data/diagnostic_queries.json").read_text(encoding="utf-8"))
    retrieval = []
    answers = []
    with closing(connect(index)) as conn:
        for case in fixtures:
            hits = search(conn, case["question"], 5)
            rank = next((i for i, hit in enumerate(hits, 1)
                         if (hit["doc_id"], hit["page"]) == (case["doc_id"], case["pdf_page"])), None)
            retrieval.append({
                **case, "expected_page_rank": rank,
                "hits": [{**{k: v for k, v in hit.items() if k != "text"},
                          "preview": " ".join(hit["text"].split()[:12])} for hit in hits],
            })
            result = answer(conn, case["question"])
            for ref in result["citations"]:
                ref["verified_against_pdf"] = verify_citation(papers_dir, ref)
            answers.append({"id": case["id"], **result})
        diagnostic_results = []
        for case in diagnostics:
            top = search(conn, case["question"], 1)
            result = answer(conn, case["question"])
            ranked_page = {"doc_id": top[0]["doc_id"], "pdf_page": top[0]["page"]} if top else None
            diagnostic_results.append({**case, "top_ranked_page": ranked_page,
                                       "answer_status": result["status"],
                                       "answer_sources": [ref["doc_id"] for ref in result["citations"]]})
        comparisons = compare(conn, papers_dir)
        trend_output = trends(conn)
    summary = {
        "papers_indexed": sum(row["status"] == "indexed" for row in ingestion["documents"]),
        "pdf_pages": ingestion["pages"], "indexed_passages": ingestion["passages"],
        "expected_pages_in_top_5": sum(row["expected_page_rank"] is not None for row in retrieval),
        "queries_with_expected_page": sum(row["doc_id"] is not None for row in retrieval),
        "answers_with_excerpts": sum(row["status"] == "excerpt_found" for row in answers),
        "citations_verified_from_source_pdf": sum(ref["verified_against_pdf"] for item in answers for ref in item["citations"]),
        "out_of_scope_abstained": next(item["status"] for item in answers if item["id"] == "outside-corpus")
        == "insufficient_evidence",
        "comparison_examples": len(comparisons["comparisons"]), "trend_corpus_documents": trend_output["papers_counted"],
    }
    write_json(output_dir / "m1_ingestion.json", ingestion)
    write_json(output_dir / "m2_retrieval.json", {"cases": retrieval})
    write_json(output_dir / "m3_answers.json", {"cases": answers})
    write_json(output_dir / "retrieval_diagnostics.json", {"cases": diagnostic_results})
    write_json(output_dir / "m4_comparisons.json", comparisons)
    write_json(output_dir / "m5_trends.json", trend_output)
    write_json(output_dir / "summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Scientific literature prototype")
    parser.add_argument("--papers", type=Path, default=ROOT / "data/papers")
    parser.add_argument("--index", type=Path, default=ROOT / "evidence/library.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("index")
    demo_parser = commands.add_parser("demo")
    demo_parser.add_argument("--output", type=Path, default=ROOT / "evidence")
    search_parser = commands.add_parser("search")
    search_parser.add_argument("question")
    search_parser.add_argument("--limit", type=int, choices=range(1, 21), default=5)
    ask_parser = commands.add_parser("ask")
    ask_parser.add_argument("question")
    commands.add_parser("compare")
    commands.add_parser("trends")
    args = parser.parse_args()
    try:
        if args.command == "demo":
            result = demo(args.papers, args.output)
        elif args.command == "index":
            result = build_index(args.papers, args.index)
        else:
            with closing(connect(args.index)) as conn:
                if args.command == "search":
                    result = {"question": args.question, "hits": search(conn, args.question, args.limit)}
                elif args.command == "ask":
                    result = answer(conn, args.question)
                    for ref in result["citations"]:
                        ref["verified_against_pdf"] = verify_citation(args.papers, ref)
                elif args.command == "compare":
                    result = compare(conn, args.papers)
                else:
                    result = trends(conn)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
