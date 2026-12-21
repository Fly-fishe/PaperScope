"""Optional CPU ONNX dense encoder + cross-encoder baseline with versioned local index."""
from __future__ import annotations
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

import numpy as np

from .. import db
from ..config import PROJECT_ROOT, settings
from ..algorithms import query as query_rules

MODELS = PROJECT_ROOT / "data" / "models"


class SemanticUnavailable(RuntimeError):
    pass


def _manifest(role):
    path = MODELS / role / "manifest.json"
    if not path.is_file():
        raise SemanticUnavailable(f"Semantic {role} model is not installed. Run scripts/fetch_semantic_models.py.")
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=2)
def _model(role):
    try:
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise SemanticUnavailable("Install backend/requirements-semantic.txt") from exc
    _manifest(role)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 6
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(MODELS / role / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(MODELS / role / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=384)
    tokenizer.enable_padding()
    return session, tokenizer


def _forward(role, texts):
    session, tokenizer = _model(role)
    batch = tokenizer.encode_batch(texts)
    inputs = {"input_ids": np.asarray([x.ids for x in batch], dtype=np.int64),
              "attention_mask": np.asarray([x.attention_mask for x in batch], dtype=np.int64),
              "token_type_ids": np.asarray([x.type_ids for x in batch], dtype=np.int64)}
    return session.run(None, {node.name: inputs[node.name] for node in session.get_inputs()})[0]


def embed(texts, batch_size=16):
    chunks = []
    for start in range(0, len(texts), batch_size):
        output = _forward("embed", texts[start:start + batch_size])
        vectors = output[:, 0, :] if output.ndim == 3 else output
        chunks.append(vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9))
    return np.concatenate(chunks, axis=0)


def _path(project_id, strategy):
    return settings.vector_dir / f"semantic-{project_id}-{strategy}.npz"


def _rows(conn, project_id, strategy):
    return db.rows(conn, """SELECT c.id,c.text,d.sha256 FROM chunks c JOIN documents d ON d.id=c.document_id
        WHERE c.project_id=? AND c.strategy=? AND d.status='indexed' AND d.deleted_at IS NULL
        AND c.section!='references' ORDER BY c.id""", (project_id, strategy))


def _fingerprint(rows):
    return sha256("\n".join(f'{r["id"]}:{r["sha256"]}:{sha256(r["text"].encode()).hexdigest()}' for r in rows).encode()).hexdigest()


def build(conn, project_id, strategy="structural"):
    rows = _rows(conn, project_id, strategy)
    if not rows:
        raise SemanticUnavailable("Project has no indexed chunks.")
    manifest = _manifest("embed")
    path = _path(project_id, strategy)
    path.parent.mkdir(parents=True, exist_ok=True)
    fingerprint = _fingerprint(rows)
    if path.is_file():
        with np.load(path, allow_pickle=False) as existing:
            if str(existing["fingerprint"]) == fingerprint and str(existing["revision"]) == manifest["revision"]:
                return len(rows)
    start = time.perf_counter()
    vectors = []
    for offset in range(0, len(rows), 64):
        batch = rows[offset:offset+64]
        vectors.append(embed([r["text"] for r in batch]))
        print(f"semantic index {offset+len(batch)}/{len(rows)}", flush=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".npz", delete=False) as handle:
        temp = Path(handle.name)
    try:
        np.savez_compressed(temp, ids=np.array([r["id"] for r in rows]), vectors=np.concatenate(vectors),
                            fingerprint=fingerprint, revision=manifest["revision"])
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    print(f"semantic index completed in {time.perf_counter()-start:.1f}s", flush=True)
    _load.cache_clear()
    return len(rows)


@lru_cache(maxsize=4)
def _load(path, modified):
    with np.load(path, allow_pickle=False) as cache:
        return cache["ids"], cache["vectors"], str(cache["fingerprint"]), str(cache["revision"])


def available(project_id, strategy):
    return _path(project_id, strategy).is_file() and (MODELS/"embed"/"manifest.json").is_file() and (MODELS/"rerank"/"manifest.json").is_file()


def retrieve(conn, project_id, question, options):
    from . import retrieval
    started = time.perf_counter()
    strategy = options.strategy or retrieval.project_strategy(conn, project_id)
    path = _path(project_id, strategy)
    if not available(project_id, strategy):
        raise SemanticUnavailable("Semantic index or reranker is unavailable for this project.")
    ids, vectors, fingerprint, revision = _load(path, path.stat().st_mtime_ns)
    source_rows = _rows(conn, project_id, strategy)
    if fingerprint != _fingerprint(source_rows) or revision != _manifest("embed")["revision"]:
        raise SemanticUnavailable("Semantic index is stale. Rebuild it with scripts/build_semantic_index.py.")
    filters, params = retrieval._filters(options)
    allowed = {r[0] for r in conn.execute(f"""SELECT c.id FROM chunks c JOIN documents d ON d.id=c.document_id
        WHERE c.project_id=? AND c.strategy=? AND d.status='indexed' AND d.deleted_at IS NULL {filters}""",
        (project_id, strategy, *params))}
    plan = query_rules.plan(question, adaptive=False)
    sparse = retrieval.sparse_search(conn, project_id, strategy, plan.subqueries, options)
    query_vector = embed(["Represent this sentence for searching relevant passages: " + question])[0]
    indices = np.flatnonzero(np.isin(ids, list(allowed)))
    order = indices[np.argsort(-(vectors[indices] @ query_vector))[:150]]
    dense = {int(ids[i]): (retrieval._rank_score(rank), float(vectors[i] @ query_vector))
             for rank, i in enumerate(order, 1)}
    candidates = sorted(set(sparse)|set(dense), key=lambda cid: (
        -(sparse.get(cid, {}).get("score",0.)+dense.get(cid,(0.,0.))[0]),cid))[:max(30,options.k)]
    items = []
    if candidates:
        rows = db.rows(conn, f"""SELECT c.id AS chunk_id,c.document_id,c.page,c.chunk_no,c.section,c.heading,
            c.char_start,c.char_end,c.text,d.title,d.year,d.authors,d.venue,d.url,d.file_type,d.location_unit
            FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.id IN ({','.join('?' for _ in candidates)})""", tuple(candidates))
        by_id = {r["chunk_id"]:r for r in rows}
        pairs = [(question, by_id[cid]["text"]) for cid in candidates]
        logits = np.concatenate([_forward("rerank", pairs[i:i+8]).reshape(-1) for i in range(0,len(pairs),8)])
        probs = 1/(1+np.exp(-np.clip(logits,-30,30)))
        for cid,score in zip(candidates,probs):
            s = sparse.get(cid,{}).get("score",0.)
            d, cosine = dense.get(cid,(0.,0.))
            items.append({**by_id[cid],"final_score":round(.8*float(score)+.1*(s+d),4),
                "sparse_score":round(s,4),"dense_score":round(d,4),"meta_score":0.,"cosine":round(cosine,4)})
    items.sort(key=lambda r:(-r["final_score"],r["chunk_id"]))
    seen=set()
    ranked=[]
    duplicate_ratio = 1-len({(r["document_id"],r["page"]) for r in items[:options.k]})/len(items[:options.k]) if items else 0.
    for item in items:
        key=(item["document_id"],item["page"])
        if options.dedupe_pages and key in seen:
            continue
        seen.add(key)
        item["rank"]=len(ranked)+1
        ranked.append(item)
        if len(ranked)>=options.k:
            break
    return {"plan":plan.to_dict(),"method":"semantic","strategy":strategy,"alpha":.5,"beta":0.,
            "results":ranked,"pool_size":len(candidates),"duplicate_ratio":round(duplicate_ratio,4),
            "elapsed_ms":round((time.perf_counter()-started)*1000),
            "semantic_models":{"embed":_manifest("embed"),"rerank":_manifest("rerank")}}
