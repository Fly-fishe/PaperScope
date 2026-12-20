"""Walk the demo flow against a running server and check every step.

    python scripts/smoke_demo.py [--base http://127.0.0.1:8000]

Signs in with the demo account, imports the demo project (or reuses one), waits for indexing, then
runs the prepared demo questions, a comparison and a review. Exits non-zero on the first failure.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEMO = json.loads((ROOT / "data/evaluation/demo_questions.json").read_text(encoding="utf-8"))


def check(condition: bool, message: str) -> None:
    print(("  ok   " if condition else "  FAIL ") + message)
    if not condition:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--email", default="demo@example.com")
    parser.add_argument("--password", default="demo12345")
    args = parser.parse_args()
    client = httpx.Client(base_url=args.base + "/api/v1", timeout=120)

    print("1. sign in")
    token = client.post("/auth/login", json={"email": args.email, "password": args.password}).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    check(client.get("/auth/me").status_code == 200, "demo account signed in")

    print("2. demo project and indexing")
    projects = [p for p in client.get("/projects").json() if p["name"].startswith("检索增强生成")]
    project = projects[0] if projects else client.post("/projects/demo").json()
    base = f"/projects/{project['id']}"
    deadline = time.time() + 300
    while time.time() < deadline:
        docs = client.get(f"{base}/documents").json()
        if docs and all(d["status"] in {"indexed", "failed"} for d in docs):
            break
        time.sleep(2)
    indexed = [d for d in docs if d["status"] == "indexed"]
    check(len(indexed) == len(docs) >= 10, f"{len(indexed)}/{len(docs)} papers indexed, {sum(d['pages'] for d in indexed)} pages")

    print("3. demo questions")
    for case in DEMO["questions"]:
        answer = client.post(f"{base}/answers", json={"question": case["question"]}).json()
        cited = {c["document_title"] for c in answer["citations"]}
        verified = all(c["verified"] for c in answer["citations"])
        if case["expect"] == "insufficient_evidence":
            check(answer["status"] == "insufficient_evidence", f"abstains: {case['question'][:60]}")
            continue
        hit = any(any(t.lower() in title.lower() for title in cited) for t in case["expect_titles"])
        check(answer["status"] == "answered" and verified and hit and len(answer["citations"]) >= case.get("min_citations", 1),
              f"{len(answer['citations'])} verified citation(s), score {answer['confidence']['total']}: {case['question'][:60]}")

    print("4. comparison")
    by_key = {d["title"]: d["id"] for d in indexed}
    comparison = DEMO["comparison"]
    ids = [by_key[t] for t in by_key if any(t.startswith(p) for p in comparison["title_prefixes"])]
    result = client.post(f"{base}/comparisons", json={"claim": comparison["claim"], "document_ids": ids}).json()
    check(result["conflict"]["level"] in comparison["accept_levels"],
          f"{result['conflict']['label']} across {len(ids)} papers, citations verified {result['citation_completeness']}")

    print("5. review and trends")
    review = client.post(f"{base}/reviews", json={}).json()
    statuses = {t["label"]: t["trend"]["status"] for t in review["topics"]}
    check(len(review["topics"]) >= 2 and review["sources"], f"{len(review['topics'])} topics {statuses}, {len(review['sources'])} cited sentences")
    print("All demo steps passed.")


if __name__ == "__main__":
    main()
