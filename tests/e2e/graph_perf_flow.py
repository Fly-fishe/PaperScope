"""Large-graph rendering performance check (500 nodes) against a live server.

    python tests/e2e/graph_perf_flow.py [--base http://127.0.0.1:8011] [--channel chrome]
        [--db data/dev_v2/app.sqlite3]

Creates a temporary demo-owned project, seeds 500 knowledge nodes and ~1000 edges directly in
SQLite (same database the running server uses), then measures how long the graph page needs to
render them in Chrome, and finally deletes the project.
"""
import argparse
import json
import random
import sqlite3
import string
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
RESULTS = Path(__file__).with_name("graph_perf_results.json")
results = []


def record(cid, desc, ok, detail=""):
    results.append({"id": cid, "desc": desc, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:400]})
    print(("PASS " if ok else "FAIL ") + cid + " " + desc + ("" if ok else " :: " + str(detail)[:300]), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--db", default=str(ROOT / "data" / "dev_v2" / "app.sqlite3"))
    args = parser.parse_args()
    base = args.base.rstrip("/")
    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    api = httpx.Client(base_url=base + "/api/v1", timeout=120)
    token = api.post("/auth/login", json=api.get("/auth/demo").json()).json()["token"]
    h = {"Authorization": "Bearer " + token}
    pid = api.post("/projects", json={"name": f"图谱压测 {rnd}"}, headers=h).json()["id"]
    try:
        conn = sqlite3.connect(args.db, timeout=30)
        conn.execute("PRAGMA busy_timeout = 30000")
        kinds = ["topic", "method", "dataset", "claim", "metric", "note"]
        nodes = [(pid, kinds[i % len(kinds)], f"perf-{rnd}-{i}", f"压测节点 {i}", "", "{}", "user", "accepted")
                 for i in range(500)]
        conn.executemany("INSERT INTO knowledge_nodes(project_id,kind,canonical_key,title,description,properties,origin,status) "
                         "VALUES(?,?,?,?,?,?,?,?)", nodes)
        ids = [r[0] for r in conn.execute("SELECT id FROM knowledge_nodes WHERE project_id=? ORDER BY id", (pid,))]
        pairs = set()
        for i in range(len(ids) - 1):
            pairs.add((ids[i], ids[i + 1]))
        rng = random.Random(7)
        while len(pairs) < 1000:
            a, b = rng.sample(ids, 2)
            pairs.add((a, b))
        conn.executemany("INSERT OR IGNORE INTO knowledge_edges(project_id,source_id,target_id,relation,origin,status) "
                         "VALUES(?,?,?,?,?,?)",
                         [(pid, a, b, "RELATED_TO", "user", "accepted") for a, b in pairs])
        conn.commit()
        conn.close()
        g = api.get(f"/projects/{pid}/graph?limit=500", headers=h).json()
        record("GP-01", "种子数据：图谱接口返回 500 节点与 1000 关系",
               g.get("total_nodes") == 500 and len(g.get("nodes", [])) == 500 and len(g.get("edges", [])) >= 500,
               {"total_nodes": g.get("total_nodes"), "nodes": len(g.get("nodes", [])), "edges": len(g.get("edges", []))})

        with sync_playwright() as p:
            browser = p.chromium.launch(channel=args.channel, headless=True)
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            page.set_default_timeout(30000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(base + "/login")
            page.get_by_role("button", name="使用演示账号登录").click()
            page.wait_for_url(base + "/", timeout=15000)
            t0 = time.perf_counter()
            page.goto(base + f"/projects/{pid}/graph")
            expect(page.locator(".graph-canvas")).to_be_visible(timeout=30000)
            page.wait_for_function("() => !document.querySelector('.graph-overlay')", timeout=30000)
            render_ms = round((time.perf_counter() - t0) * 1000, 1)
            page.wait_for_timeout(800)
            has_canvas = page.locator(".graph-canvas canvas, .graph-canvas svg").count()
            record("GP-02", "浏览器渲染 500 节点图谱无报错且在 15s 内完成",
                   render_ms < 15000 and has_canvas > 0 and len(errors) == 0,
                   {"render_ms": render_ms, "canvas_elements": has_canvas, "errors": errors[:2]})
            results.append({"id": "INFO-GRAPH", "desc": "500 节点图谱渲染耗时", "status": "INFO",
                            "detail": f"render_ms={render_ms} edges_loaded={len(g.get('edges', []))}"})
            print(f"INFO-GRAPH render_ms={render_ms} canvas_elements={has_canvas}")
            browser.close()
    finally:
        try:
            api.delete(f"/projects/{pid}", headers=h)
        except Exception:
            pass
    passed = sum(1 for x in results if x["status"] == "PASS")
    total = sum(1 for x in results if x["status"] != "INFO")
    print(f"\nTOTAL {total} PASS {passed} FAIL {total - passed}")
    RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
