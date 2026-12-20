"""Run every module experiment on the demo corpus in an isolated data directory.

    python experiments/run_all.py [--workdir experiments/workdir]

Writes data/evaluation/results/<timestamp>.json and latest.json. The run is deterministic: fixed
corpus (SHA-256 checked), fixed label files, fixed SVD seed, and dev-only weight selection.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workdir", type=Path, default=ROOT / "experiments/workdir")
    args = parser.parse_args()
    workdir = args.workdir.resolve()
    shutil.rmtree(workdir, ignore_errors=True)
    os.environ["DATA_DIR"] = str(workdir)
    os.environ["DB_PATH"] = str(workdir / "experiment.sqlite3")
    sys.path.insert(0, str(ROOT / "backend"))

    from app import db
    from app.config import settings
    from app.main import init_database
    from app.services import evaluation, ingest

    init_database()
    manifest = ingest.load_manifest()
    started = time.perf_counter()
    with db.session() as conn:
        user_id = conn.execute("SELECT id FROM users WHERE email = ?", (settings.demo_email,)).fetchone()[0]
        project_id = conn.execute("INSERT INTO projects(name, owner_id) VALUES ('evaluation corpus', ?)", (user_id,)).lastrowid
        conn.execute("INSERT INTO project_members VALUES (?, ?, 'owner')", (project_id, user_id))
        tasks = []
        for entry in manifest:
            data = (settings.demo_papers_dir / entry["file"]).read_bytes()
            if sha256(data).hexdigest() != entry["sha256"]:
                raise SystemExit(f"{entry['file']} does not match the manifest checksum")
            tasks.append(ingest.create_document(conn, project_id, user_id, entry["file"], data, entry)[1])
    ingest.run_tasks(tasks)
    ingest_ms = round((time.perf_counter() - started) * 1000)
    with db.session() as conn:
        failed = conn.execute("SELECT file_name, error_code FROM documents WHERE status != 'indexed'").fetchall()
        if failed:
            raise SystemExit(f"Indexing failed: {[tuple(f) for f in failed]}")
        print(f"Indexed {len(tasks)} documents in {ingest_ms} ms; running experiments ...", flush=True)
        results = evaluation.run_all(conn, project_id)
    results["ingest_ms"] = ingest_ms
    results["created_at"] = datetime.now().isoformat(timespec="seconds")
    results["environment"] = {"python": sys.version.split()[0]}
    out_dir = settings.evaluation_dir / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    text = json.dumps(results, ensure_ascii=False, indent=1)
    (out_dir / f"run-{stamp}.json").write_text(text, encoding="utf-8")
    (out_dir / "latest.json").write_text(text, encoding="utf-8")
    test = results["retrieval"]["methods"]
    print("Test split (document level):")
    for name, run in test.items():
        s = run["test"]["summary"]
        print(f"  {name:26s} R@5 {s['recall@5']:.3f}  R@10 {s['recall@10']:.3f}  MRR {s['mrr']:.3f}  nDCG@10 {s['ndcg@10']:.3f}")
    a = results["answers"]
    print(f"Answers: {a['answered']}/{a['in_domain']} answered, citation precision {a['citation_precision']}, "
          f"verified {a['verified_rate']}, out-of-corpus abstained {a['out_of_corpus_abstained']}/{len(a['out_of_corpus'])}")
    st = results["stance"]
    print(f"Stance: macro-F1 {st['fine']['macro_f1']} (coarse {st['coarse']['macro_f1']}), conflict agreement {st['conflict_agreement']}")
    print(f"Topics: {json.dumps(results['topics']['variants'], ensure_ascii=False)}")
    print(f"Wrote {out_dir / f'run-{stamp}.json'}")


if __name__ == "__main__":
    main()
