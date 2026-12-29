"""Search (M2), answers (M3), comparisons (M4), reviews and trends (M5)."""

from __future__ import annotations

import json
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from .. import db
from ..security import api_error, current_user, get_conn, require_project
from ..services import answer as answer_service
from ..services import compare as compare_service
from ..services import review as review_service
from ..services.retrieval import Options, retrieve
from ..services.semantic_retrieval import SemanticUnavailable

router = APIRouter(prefix="/projects/{project_id}", tags=["analysis"])


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    method: Literal["bm25", "dense", "fixed", "dynamic", "wiki", "evidence", "semantic", "evidence_semantic"] = "dynamic"
    k: int = Field(default=10, ge=1, le=50)
    document_ids: list[int] | None = None
    strategy: Literal["fixed", "structural"] | None = None
    query_mode: Literal["auto","rules","llm"] = "auto"


class AnswerIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)
    engine: Literal["extractive", "llm", "paperqa"] = "extractive"
    conversation_id: int | None = None
    document_ids: list[int] | None = None
    fallback: bool = True
    retrieval_method: Literal["dynamic", "wiki", "evidence", "evidence_semantic"] = "dynamic"


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class CompareIn(BaseModel):
    claim: str = Field(min_length=5, max_length=500)
    document_ids: list[int] = Field(min_length=2, max_length=12)
    engine: Literal["rules", "llm"] = "rules"


class ReviewIn(BaseModel):
    year_from: int | None = None
    year_to: int | None = None
    time_weight: float = Field(default=0.3, ge=0, le=0.9)
    tau: float = Field(default=2.0, gt=0, le=20)
    k: int | None = Field(default=None, ge=2, le=12)


class DraftIn(BaseModel):
    draft: str = Field(max_length=200_000)
    base_revision: int | None = Field(default=None, ge=1)


def _record_run(conn, project_id, kind, config, metrics, elapsed_ms):
    conn.execute("INSERT INTO algorithm_runs(project_id, kind, config, metrics, duration_ms) VALUES (?, ?, ?, ?, ?)",
                 (project_id, kind, db.dumps(config), db.dumps(metrics), elapsed_ms))


@router.post("/search")
def search(project_id: int, body: SearchIn, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    if body.method in {"evidence", "evidence_semantic"}:
        from ..services.evidence_search import search as evidence_search
        try:
            result = evidence_search(conn, project_id, body.query, k=body.k, document_ids=body.document_ids, strategy=body.strategy, query_mode=body.query_mode, base_method="semantic" if body.method=="evidence_semantic" else "dynamic")
        except SemanticUnavailable as exc:
            raise api_error(409,"semantic_unavailable",str(exc)) from exc
    elif body.method == "wiki":
        from ..services.wiki_search import integrated_search
        result = integrated_search(conn, project_id, body.query, k=body.k, document_ids=body.document_ids)
    else:
        try:
            result = retrieve(conn, project_id, body.query, Options(method=body.method,k=body.k,document_ids=body.document_ids,strategy=body.strategy))
        except SemanticUnavailable as exc:
            raise api_error(409,"semantic_unavailable",str(exc)) from exc
    config = {"method":body.method,"strategy":result["strategy"],"alpha":result["alpha"]}
    if body.method=="wiki":
        config.update({"wiki_revisions":[{"id":w["id"],"revision":w["revision"]} for w in result["wiki_results"]],"expanded_query":result["expanded_query"],"weights":[0.7,0.3],"candidate_status":"exploratory"})
    if body.method in {"evidence","evidence_semantic"}:
        config.update({"candidate_status":"exploratory", "evidence_trace": result["evidence_trace"]})
    _record_run(conn, project_id, "search", config, {"results": len(result["results"]), "duplicate_ratio": result["duplicate_ratio"]}, result["elapsed_ms"])
    return result


@router.post("/answers")
def ask(project_id: int, body: AnswerIn, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    if body.conversation_id is not None and not db.row(
            conn, "SELECT id FROM conversations WHERE id = ? AND project_id = ? AND user_id = ?",
            (body.conversation_id, project_id, user["id"])):
        raise api_error(404, "conversation_not_found", "Conversation not found.")
    retrieved = None
    if body.retrieval_method in {"evidence","evidence_semantic"}:
        from ..services.evidence_search import search as evidence_search
        try:
            retrieved = evidence_search(conn, project_id, body.question, k=answer_service.CANDIDATE_CHUNKS, document_ids=body.document_ids, query_mode="llm" if body.engine=="llm" else "auto",base_method="semantic" if body.retrieval_method=="evidence_semantic" else "dynamic")
        except SemanticUnavailable as exc:
            raise api_error(409,"semantic_unavailable",str(exc)) from exc
    elif body.retrieval_method == "wiki":
        from ..services.wiki_search import integrated_search
        retrieved = integrated_search(conn, project_id, body.question, k=answer_service.CANDIDATE_CHUNKS, document_ids=body.document_ids)
    result = answer_service.answer(conn, project_id, body.question, body.engine, body.document_ids, body.fallback, retrieval_override=retrieved)
    ids = answer_service.persist(conn, project_id, user["id"], body.conversation_id, result)
    _record_run(conn, project_id, "answer", result["config"],
                {"status": result["status"], "citations": len(result["citations"]),
                 "verified": sum(c.get("verified", False) for c in result["citations"]),
                 "confidence": (result["confidence"] or {}).get("total")}, result["elapsed_ms"])
    return {**result, **ids}


def _message(conn, project_id, user, message_id) -> dict:
    found = db.row(conn, "SELECT m.* FROM messages m JOIN conversations c ON c.id = m.conversation_id "
                         "WHERE m.id = ? AND m.project_id = ? AND m.role = 'assistant' AND c.user_id = ?",
                   (message_id, project_id, user["id"]))
    if not found:
        raise api_error(404, "answer_not_found", "Answer not found.")
    payload = json.loads(found.pop("payload"))
    return {**payload, "message_id": found["id"], "conversation_id": found["conversation_id"],
            "favorite": bool(found["favorite"]), "created_at": found["created_at"],
            "feedback": db.row(conn, "SELECT rating, comment FROM feedback WHERE message_id = ? AND user_id = ?",
                               (message_id, user["id"]))}


@router.get("/answers/{message_id}")
def get_answer(project_id: int, message_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    return _message(conn, project_id, user, message_id)


@router.post("/answers/{message_id}/feedback")
def feedback(project_id: int, message_id: int, body: FeedbackIn, user: dict = Depends(current_user),
             conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    _message(conn, project_id, user, message_id)
    conn.execute("INSERT INTO feedback(message_id, user_id, rating, comment) VALUES (?, ?, ?, ?) "
                 "ON CONFLICT(message_id, user_id) DO UPDATE SET rating = excluded.rating, comment = excluded.comment",
                 (message_id, user["id"], body.rating, body.comment))
    return {"ok": True}


@router.post("/answers/{message_id}/favorite")
def favorite(project_id: int, message_id: int, value: bool = True, user: dict = Depends(current_user),
             conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    _message(conn, project_id, user, message_id)
    conn.execute("UPDATE messages SET favorite = ? WHERE id = ?", (int(value), message_id))
    return {"favorite": value}


@router.get("/answers/{message_id}/export", response_class=PlainTextResponse)
def export_answer(project_id: int, message_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    item = _message(conn, project_id, user, message_id)
    lines = [f"# {item['question']}", "", item["answer"] or "（证据不足，系统未生成回答）", ""]
    if item.get("confidence"):
        c = item["confidence"]
        lines += [f"**证据评分：** {c['total']}（{c['level']}）；" + "，".join(f"{k} {v}" for k, v in c["components"].items()), ""]
    lines += ["## 引用", ""]
    for marker, cite in enumerate(item["citations"], 1):
        status = "已核验" if cite.get("verified") else "未核验"
        lines.append(f"[{marker}] {cite['document_title']} ({cite.get('year') or 'n.d.'}), p.{cite['page']}（{status}）")
        lines.append(f"> {cite['excerpt']}")
        lines.append("")
    return "\n".join(lines)


@router.get("/conversations")
def conversations(project_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    return db.rows(conn, """SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id AND m.role = 'assistant') AS answers,
                                   (SELECT MAX(favorite) FROM messages m WHERE m.conversation_id = c.id) AS has_favorite
                            FROM conversations c WHERE c.project_id = ? AND c.user_id = ? ORDER BY c.updated_at DESC, c.id DESC""",
                   (project_id, user["id"]))


@router.get("/conversations/{conversation_id}")
def conversation(project_id: int, conversation_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    found = db.row(conn, "SELECT * FROM conversations WHERE id = ? AND project_id = ? AND user_id = ?",
                   (conversation_id, project_id, user["id"]))
    if not found:
        raise api_error(404, "conversation_not_found", "Conversation not found.")
    messages = db.rows(conn, "SELECT id, role, content, status, favorite, created_at FROM messages WHERE conversation_id = ? ORDER BY id",
                       (conversation_id,))
    for message in messages:
        if message["role"] == "assistant":
            message["answer"] = _message(conn, project_id, user, message["id"])
    return {**found, "messages": messages}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(project_id: int, conversation_id: int, user: dict = Depends(current_user),
                        conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    conn.execute("DELETE FROM citations WHERE message_id IN (SELECT id FROM messages WHERE conversation_id = ?)",
                 (conversation_id,))
    conn.execute("DELETE FROM evidence WHERE message_id IN (SELECT id FROM messages WHERE conversation_id = ?)", (conversation_id,))
    deleted = conn.execute("DELETE FROM conversations WHERE id = ? AND project_id = ? AND user_id = ?",
                           (conversation_id, project_id, user["id"])).rowcount
    if not deleted:
        raise api_error(404, "conversation_not_found", "Conversation not found.")
    return {"ok": True}


@router.post("/comparisons")
def create_comparison(project_id: int, body: CompareIn, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    result = compare_service.compare(conn, project_id, body.claim, body.document_ids, body.engine)
    if len(result["papers"]) < 2:
        raise api_error(422, "not_enough_documents", "Select at least two indexed documents from this project.")
    run_id = conn.execute("INSERT INTO comparison_runs(project_id, user_id, claim, document_ids, result, config, duration_ms) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?)", (project_id, user["id"], body.claim, db.dumps(body.document_ids),
                                                           db.dumps(result), db.dumps(result["config"]), result["elapsed_ms"])).lastrowid
    _record_run(conn, project_id, "comparison", result["config"],
                {"level": result["conflict"]["level"], "distribution": result["distribution"]}, result["elapsed_ms"])
    return {"id": run_id, **result}


@router.get("/comparisons")
def list_comparisons(project_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    found = db.rows(conn, "SELECT id, claim, document_ids, result, created_at FROM comparison_runs WHERE project_id = ? "
                          "ORDER BY id DESC LIMIT 50", (project_id,))
    for item in found:
        result = json.loads(item.pop("result"))
        item.update({"document_ids": json.loads(item["document_ids"]), "level": result["conflict"]["level"],
                     "label": result["conflict"]["label"]})
    return found


@router.get("/comparisons/{run_id}")
def get_comparison(project_id: int, run_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    found = db.row(conn, "SELECT * FROM comparison_runs WHERE id = ? AND project_id = ?", (run_id, project_id))
    if not found:
        raise api_error(404, "comparison_not_found", "Comparison not found.")
    return {"id": run_id, "created_at": found["created_at"], **json.loads(found["result"])}


@router.post("/reviews")
def create_review(project_id: int, body: ReviewIn, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    try:
        result = review_service.analyze(conn, project_id, body.year_from, body.year_to, body.time_weight, body.tau, body.k)
    except review_service.ReviewError as error:
        raise api_error(422, "insufficient_documents", str(error)) from error
    run_id = conn.execute("INSERT INTO review_runs(project_id, user_id, params, result, draft, duration_ms) VALUES (?, ?, ?, ?, ?, ?)",
                          (project_id, user["id"], db.dumps(body.model_dump()), db.dumps(result), result["draft"],
                           result["elapsed_ms"])).lastrowid
    conn.execute("INSERT INTO review_revisions(review_id,revision,draft,author_id) VALUES(?,1,?,?)",(run_id,result["draft"],user["id"]))
    _record_run(conn, project_id, "review", result["params"], result["variants"], result["elapsed_ms"])
    return {"id": run_id, "revision":1, **result}


@router.get("/reviews")
def list_reviews(project_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    return db.rows(conn, "SELECT id, params, created_at, updated_at FROM review_runs WHERE project_id = ? ORDER BY id DESC LIMIT 30",
                   (project_id,))


@router.get("/reviews/{run_id}")
def get_review(project_id: int, run_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    found = db.row(conn, "SELECT * FROM review_runs WHERE id = ? AND project_id = ?", (run_id, project_id))
    if not found:
        raise api_error(404, "review_not_found", "Review not found.")
    revision=conn.execute("SELECT COALESCE(MAX(revision),1) FROM review_revisions WHERE review_id=?",(run_id,)).fetchone()[0]
    return {**json.loads(found["result"]), "id": run_id, "draft": found["draft"], "updated_at": found["updated_at"],"revision":revision}


@router.put("/reviews/{run_id}/draft")
def save_draft(project_id: int, run_id: int, body: DraftIn, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id, "editor")
    review=db.row(conn,"SELECT id,draft FROM review_runs WHERE project_id=? AND id=?",(project_id,run_id))
    if not review:
        raise api_error(404,"review_not_found","Review not found.")
    revision=conn.execute("SELECT COALESCE(MAX(revision),0) FROM review_revisions WHERE review_id=?",(run_id,)).fetchone()[0]
    if body.base_revision is not None and body.base_revision!=revision:
        raise api_error(409,"revision_conflict","综述已更新，请重新加载最新版本。",revision=revision)
    if body.draft==review["draft"]:
        return {"ok":True,"revision":revision}
    conn.execute("UPDATE review_runs SET draft=?,updated_at=datetime('now') WHERE id=? AND project_id=?",(body.draft,run_id,project_id))
    conn.execute("INSERT INTO review_revisions(review_id,revision,draft,author_id) VALUES(?,?,?,?)",(run_id,revision+1,body.draft,user["id"]))
    return {"ok":True,"revision":revision+1}

@router.get("/reviews/{run_id}/revisions")
def review_revisions(project_id:int,run_id:int,user:dict=Depends(current_user),conn=Depends(get_conn)):
    require_project(conn,user,project_id)
    if not db.row(conn,"SELECT id FROM review_runs WHERE id=? AND project_id=?",(run_id,project_id)):
        raise api_error(404,"review_not_found","Review not found.")
    return db.rows(conn,"SELECT revision,draft,author_id,created_at FROM review_revisions WHERE review_id=? ORDER BY revision DESC",(run_id,))

@router.get("/reviews/{run_id}/bibtex",response_class=PlainTextResponse)
def review_bibtex(project_id:int,run_id:int,user:dict=Depends(current_user),conn=Depends(get_conn)):
    require_project(conn,user,project_id)
    review=db.row(conn,"SELECT result FROM review_runs WHERE id=? AND project_id=?",(run_id,project_id))
    if not review:raise api_error(404,"review_not_found","Review not found.")
    ids=list(dict.fromkeys(s["document_id"] for s in json.loads(review["result"]).get("sources",[])))
    out=[]
    def esc(value):return str(value or "").replace(chr(92)," ").replace("{","(").replace("}",")").replace(chr(10)," ")
    for did in ids:
        d=db.row(conn,"SELECT title,authors,year,venue,doi,url FROM documents WHERE id=? AND project_id=?",(did,project_id))
        if not d:continue
        fields=[]
        for label,key in (("title","title"),("author","authors"),("year","year"),("journal","venue"),("doi","doi"),("url","url")):
            if d[key]:fields.append(f"  {label} = {{{esc(d[key])}}}")
        out.append("@misc{paperscope"+str(did)+",\n"+",\n".join(fields)+"\n}")
    return "\n\n".join(out)


@router.get("/trends")
def trends(project_id: int, year_from: int | None = None, year_to: int | None = None, user: dict = Depends(current_user),
           conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    try:
        result = review_service.analyze(conn, project_id, year_from, year_to)
    except review_service.ReviewError as error:
        raise api_error(422, "insufficient_documents", str(error)) from error
    return {k: result[k] for k in ("documents", "corpus_by_year", "topics", "tag_baseline", "variants", "warnings")}


@router.get("/stats")
def stats(project_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_conn)):
    require_project(conn, user, project_id)
    answers = db.rows(conn, "SELECT status, payload FROM messages WHERE project_id = ? AND role = 'assistant'", (project_id,))
    confidences, elapsed, verified, total_cites = [], [], 0, 0
    for a in answers:
        payload = json.loads(a["payload"])
        elapsed.append(payload.get("elapsed_ms", 0))
        if payload.get("confidence"):
            confidences.append(payload["confidence"]["total"])
        total_cites += len(payload.get("citations", []))
        verified += sum(c.get("verified", False) for c in payload.get("citations", []))
    ratings = db.rows(conn, "SELECT f.rating FROM feedback f JOIN messages m ON m.id = f.message_id WHERE m.project_id = ?", (project_id,))
    return {
        "documents": db.row(conn, "SELECT COUNT(*) AS n, COALESCE(SUM(pages), 0) AS pages FROM documents WHERE project_id = ? "
                                  "AND status = 'indexed' AND deleted_at IS NULL", (project_id,)),
        "answers": len(answers),
        "status_counts": {s: sum(a["status"] == s for a in answers) for s in ("answered", "insufficient_evidence", "model_unavailable")},
        "avg_response_ms": round(sum(elapsed) / len(elapsed)) if elapsed else None,
        "confidence_values": confidences, "citations": total_cites, "verified_citations": verified,
        "feedback": {"count": len(ratings), "useful_rate": round(sum(r["rating"] >= 4 for r in ratings) / len(ratings), 3) if ratings else None},
        "comparisons": db.row(conn, "SELECT COUNT(*) AS n FROM comparison_runs WHERE project_id = ?", (project_id,))["n"],
        "reviews": db.row(conn, "SELECT COUNT(*) AS n FROM review_runs WHERE project_id = ?", (project_id,))["n"],
    }
