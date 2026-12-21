"""Exploratory v2 retrieval diagnostic on the 12 public demo development questions.

No tuning or training. The historical demo test rows are excluded. This is a
development diagnostic, not a paper claim or independent confirmation.
"""

from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("DATA_DIR", str(ROOT / "data/dev_v2"))
sys.path.insert(0, str(ROOT / "backend"))
from app import db
from app.algorithms import metrics
from app.services import knowledge, retrieval


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=int, default=1)
    parser.add_argument("--output", type=Path, default=ROOT / "data/dev_v2/graph-dev-pilot.json")
    args = parser.parse_args()
    tasks = [
        q
        for q in json.loads((ROOT / "data/evaluation/retrieval_queries.json").read_text(encoding="utf-8"))["queries"]
        if q["split"] == "dev"
    ]
    rows = []
    with db.session() as conn:
        source_map = {
            d["id"]: d["source_key"]
            for d in db.rows(
                conn, "SELECT id,source_key FROM documents WHERE project_id=? AND deleted_at IS NULL", (args.project,)
            )
        }
        assert len(source_map) == 14 and all(source_map.values()), "Use the 14-paper demo project."
        for q in tasks:
            relevant = q["relevant"]
            cases = {}
            for method in ("bm25", "dense", "dynamic", "graph_exploratory"):
                start = time.perf_counter()
                if method == "graph_exploratory":
                    scope, result = knowledge.graph_retrieve(conn, args.project, q["query"], k=10)
                else:
                    result = retrieval.retrieve(conn, args.project, q["query"], retrieval.Options(method=method, k=10))
                    scope = {}
                ranked = list(dict.fromkeys(source_map[r["document_id"]] for r in result["results"]))
                cases[method] = {
                    "recall@5": metrics.recall_at(ranked, relevant, 5),
                    "ndcg@10": metrics.ndcg_at(ranked, relevant, 10),
                    "mrr": metrics.mrr(ranked, relevant),
                    "ranked": ranked,
                    "elapsed_ms": round((time.perf_counter() - start) * 1000, 1),
                    "seed_count": len(scope.get("seed_ids", [])),
                }
            rows.append({"id": q["id"], "kind": q["kind"], "methods": cases})
    summary = {
        m: {
            metric: metrics.mean([row["methods"][m][metric] for row in rows])
            for metric in ("recall@5", "ndcg@10", "mrr", "elapsed_ms")
        }
        for m in rows[0]["methods"]
    }
    output = {
        "label": "exploratory / needs validation",
        "scope": "public demo development subset; no test rows; no tuning or training",
        "project_id": args.project,
        "queries": len(rows),
        "k_chunks": 10,
        "graph_candidate_weights": {"rank": 0.85, "graph": 0.15},
        "summary": summary,
        "cases": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Saved", args.output)


if __name__ == "__main__":
    main()
