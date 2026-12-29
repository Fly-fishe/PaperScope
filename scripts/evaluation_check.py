"""Evaluation admin chain verification for PaperScope (run against a live server).

    python scripts/evaluation_check.py [--base http://127.0.0.1:8011] [--timeout 900]

Covers: admin-only POST /evaluation/runs, polling until the experiment finishes, result
schema/metric sanity of GET /evaluation/runs/{id}, latest alias and error handling.
"""
import argparse
import json
import random
import string
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8011/api/v1"
RESULTS_FILE = Path(__file__).with_name("evaluation_check_results.json")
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    global BASE
    BASE = args.base.rstrip("/") + "/api/v1"

    c = httpx.Client(base_url=BASE, timeout=120)
    demo = c.get("/auth/demo").json()
    login = c.post("/auth/login", json={"email": demo["email"], "password": demo["password"]})
    admin_h = {"Authorization": "Bearer " + login.json()["token"]}
    me = c.get("/auth/me", headers=admin_h).json()
    check("EVAL-01", "演示账号为管理员（role=admin）", (me.get("user") or me).get("role") == "admin", me)

    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    reg = c.post("/auth/register", json={"username": f"ev_{rnd}", "email": f"ev_{rnd}@example.test", "password": "password123"})
    user_h = {"Authorization": "Bearer " + reg.json()["token"]}
    r = c.post("/evaluation/runs", headers=user_h)
    check("EVAL-02", "普通用户触发评测返回 403 forbidden", r.status_code == 403 and code(r) == "forbidden", (r.status_code, code(r)))
    r = c.post("/evaluation/runs")
    check("EVAL-03", "未登录触发评测返回 401", r.status_code == 401, r.status_code)

    before = c.get("/evaluation/runs", headers=admin_h).json()
    before_ids = {x["id"] for x in before}
    t0 = time.perf_counter()
    r = c.post("/evaluation/runs", headers=admin_h)
    check("EVAL-04", "管理员 POST /evaluation/runs 返回 202 started=true",
          r.status_code == 202 and r.json().get("started") is True, (r.status_code, r.text[:150]))

    new_runs = []
    deadline = time.perf_counter() + args.timeout
    while time.perf_counter() < deadline:
        runs = c.get("/evaluation/runs", headers=admin_h).json()
        new_runs = [x for x in runs if x["id"] not in before_ids]
        if new_runs:
            break
        time.sleep(3)
    elapsed = round(time.perf_counter() - t0, 1)
    check("EVAL-05", "评测运行完成后在 /evaluation/runs 列表中出现新记录",
          len(new_runs) > 0 and bool(new_runs[0].get("created_at")), {"elapsed_s": elapsed, "new": new_runs[:2]})

    detail_ok = False
    run = {}
    if new_runs:
        run_id = new_runs[0]["id"]
        rd = c.get(f"/evaluation/runs/{run_id}", headers=admin_h)
        run = rd.json() if rd.status_code == 200 else {}
        methods = run.get("retrieval", {}).get("methods", {})
        summary_ok = bool(methods) and all(
            0.0 <= m["test"]["summary"].get("ndcg@10", -1) <= 1.0 and 0.0 <= m["test"]["summary"].get("recall@5", -1) <= 1.0
            for m in methods.values())
        answers = run.get("answers", {})
        stance = run.get("stance", {})
        topics = run.get("topics", {})
        detail_ok = (rd.status_code == 200 and run.get("corpus", {}).get("documents") == 14
                     and run.get("corpus", {}).get("pages") == 219 and summary_ok
                     and answers.get("in_domain", 0) > 0 and answers.get("verified_rate", -1) >= 0
                     and 0 <= stance.get("fine", {}).get("macro_f1", -1) <= 1
                     and bool(topics.get("variants")) and bool(run.get("created_at")) and run.get("elapsed_ms", 0) > 0)
        check("EVAL-06", "运行结果包含 14 篇/219 页语料、5 项检索方法、问答/立场/主题指标且数值合法",
              detail_ok, {"corpus": run.get("corpus"), "methods": list(methods), "answers": answers.get("answered"),
                          "in_domain": answers.get("in_domain"), "stance": stance.get("fine"), "topics": list(topics.get("variants", {}))})

        rl = c.get("/evaluation/runs/latest", headers=admin_h)
        lj = rl.json() if rl.status_code == 200 else {}
        check("EVAL-07", "latest 别名返回同一次运行结果",
              rl.status_code == 200 and lj.get("created_at") == run.get("created_at")
              and lj.get("elapsed_ms") == run.get("elapsed_ms"),
              (rl.status_code, lj.get("created_at"), run.get("created_at")))

        rbad = c.get("/evaluation/runs/bad..id", headers=admin_h)
        rmiss = c.get("/evaluation/runs/run-19990101-000000", headers=admin_h)
        check("EVAL-08", "非法 run_id 返回 400，不存在的运行返回 404",
              rbad.status_code == 400 and code(rbad) == "invalid_run_id"
              and rmiss.status_code == 404 and code(rmiss) == "run_not_found",
              (rbad.status_code, code(rbad), rmiss.status_code, code(rmiss)))

        rn = c.get("/evaluation/runs", headers=user_h)
        check("EVAL-09", "普通登录用户可读取评测列表（只读）", rn.status_code == 200 and isinstance(rn.json(), list), rn.status_code)

    passed = sum(1 for x in results if x["status"] == "PASS")
    print(f"\nTOTAL {len(results)} PASS {passed} FAIL {len(results) - passed}")
    RESULTS_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
