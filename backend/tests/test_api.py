"""End-to-end API acceptance cases for the five modules, permissions and failure states."""

from pathlib import Path

from conftest import DOCS, ROOT, register

API = "/api/v1"
DPR = ROOT / "data/demo_papers/dpr.pdf"


def test_auth_flow(client):
    headers = register(client, "carol")
    assert client.get(f"{API}/auth/me", headers=headers).json()["username"] == "carol"
    bad = client.post(f"{API}/auth/login", json={"email": "carol@test.local", "password": "wrong-password"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"
    dup = client.post(f"{API}/auth/register", json={"username": "carol", "email": "carol@test.local", "password": "password123"})
    assert dup.status_code == 409
    assert client.post(f"{API}/auth/logout", headers=headers).json()["ok"]
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401
    assert client.get(f"{API}/projects").status_code == 401


def test_demo_account_can_sign_in(client):
    demo = client.get(f"{API}/auth/demo").json()
    assert client.post(f"{API}/auth/login", json=demo).status_code == 200


def test_project_isolation_and_roles(client, alice, bob, project):
    assert client.get(f"{API}/projects/{project}", headers=bob).status_code == 404
    assert client.get(f"{API}/projects/{project}/documents", headers=bob).status_code == 404
    assert client.post(f"{API}/projects/{project}/search", json={"query": "dense retrieval"}, headers=bob).status_code == 404
    assert project not in [p["id"] for p in client.get(f"{API}/projects", headers=bob).json()]
    # Bob becomes a viewer: can read and search, cannot upload or ask.
    assert client.post(f"{API}/projects/{project}/members", json={"email": "bob@test.local", "role": "viewer"}, headers=alice).status_code == 201
    assert client.get(f"{API}/projects/{project}/documents", headers=bob).status_code == 200
    upload = client.post(f"{API}/projects/{project}/documents", files=[("files", ("x.md", b"# x\n\ntext", "text/markdown"))], headers=bob)
    assert upload.status_code == 403
    assert client.delete(f"{API}/projects/{project}", headers=bob).status_code == 403


def test_documents_indexed_with_metadata(client, alice, project):
    docs = client.get(f"{API}/projects/{project}/documents", headers=alice).json()
    assert {d["status"] for d in docs} == {"indexed"}
    assert {d["year"] for d in docs} == {2020, 2021, 2023, 2024}
    detail = client.get(f"{API}/projects/{project}/documents/{docs[0]['id']}", headers=alice).json()
    assert detail["tasks"][0]["status"] == "completed"
    assert {s["strategy"] for s in detail["sections"]} == {"fixed", "structural"}
    assert "storage_name" not in detail


def test_upload_validation(client, alice, project):
    url = f"{API}/projects/{project}/documents"
    duplicate = client.post(url, files=[("files", ("copy.md", DOCS["dense.md"].encode(), "text/markdown"))], headers=alice)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "duplicate"
    unsupported = client.post(url, files=[("files", ("run.exe", b"MZ\x90\x00", "application/octet-stream"))], headers=alice)
    assert unsupported.status_code == 415
    fake_pdf = client.post(url, files=[("files", ("fake.pdf", b"not a pdf at all", "application/pdf"))], headers=alice)
    assert fake_pdf.json()["error"]["code"] == "signature_mismatch"
    empty = client.post(url, files=[("files", ("empty.md", b"", "text/markdown"))], headers=alice)
    assert empty.status_code == 400
    big = client.post(url, files=[("files", ("big.txt", b"a " * (3 * 1024 * 1024), "text/plain"))], headers=alice)
    assert big.status_code == 413


def test_broken_pdf_fails_then_reindex(client, alice):
    project_id = client.post(f"{API}/projects", json={"name": "broken"}, headers=alice).json()["id"]
    response = client.post(f"{API}/projects/{project_id}/documents",
                           files=[("files", ("broken.pdf", b"%PDF-1.4\n%%garbage without objects", "application/pdf"))], headers=alice)
    task_id = response.json()["accepted"][0]["task_id"]
    document_id = response.json()["accepted"][0]["document_id"]
    task = client.get(f"{API}/projects/{project_id}/tasks/{task_id}", headers=alice).json()
    assert task["status"] == "failed" and task["error_code"] in {"invalid_pdf", "parse_failed", "no_text"}
    retry = client.post(f"{API}/projects/{project_id}/documents/{document_id}/reindex", headers=alice)
    assert retry.status_code == 202
    assert client.get(f"{API}/projects/{project_id}/tasks/{retry.json()['task_id']}", headers=alice).json()["status"] == "failed"


def test_search_methods(client, alice, project):
    for method in ("bm25", "dense", "fixed", "dynamic"):
        result = client.post(f"{API}/projects/{project}/search", json={"query": "dual encoder in-batch negatives", "method": method},
                             headers=alice).json()
        assert result["results"], method
        assert result["results"][0]["title"].startswith("Dense retrieval")
    plan = client.post(f"{API}/projects/{project}/search", json={"query": "Does adding more documents always help?"},
                       headers=alice).json()["plan"]
    assert plan["qtype"] == "controversial" and len(plan["subqueries"]) == 3


def test_answer_with_verified_citations_history_and_export(client, alice, project):
    response = client.post(f"{API}/projects/{project}/answers",
                           json={"question": "Does adding more retrieved documents always improve language model accuracy?"},
                           headers=alice)
    answer = response.json()
    assert answer["status"] == "answered"
    assert len(answer["citations"]) >= 2 and all(c["verified"] for c in answer["citations"])
    assert len({c["document_id"] for c in answer["citations"]}) >= 2
    assert set(answer["confidence"]["components"]) == {"relevance", "agreement", "diversity", "quality", "coverage"}
    evidence = client.get(f"{API}/projects/{project}/evidence/{answer['citations'][0]['id']}", headers=alice).json()
    assert evidence["verification"]["verified"]
    page = client.get(f"{API}/projects/{project}/documents/{evidence['document_id']}/pages/{evidence['page']}", headers=alice).json()
    assert page["text"][evidence["char_start"]:evidence["char_end"]] == evidence["excerpt"]
    reopened = client.get(f"{API}/projects/{project}/conversations/{answer['conversation_id']}", headers=alice).json()
    assert reopened["messages"][1]["answer"]["answer"] == answer["answer"]
    assert client.post(f"{API}/projects/{project}/answers/{answer['message_id']}/feedback", json={"rating": 5}, headers=alice).status_code == 200
    assert client.post(f"{API}/projects/{project}/answers/{answer['message_id']}/favorite", headers=alice).json()["favorite"]
    export = client.get(f"{API}/projects/{project}/answers/{answer['message_id']}/export", headers=alice).text
    assert "[1]" in export and "已核验" in export


def test_out_of_corpus_question_abstains(client, alice, project):
    answer = client.post(f"{API}/projects/{project}/answers", json={"question": "What is the orbital eccentricity of Halley's comet?"},
                         headers=alice).json()
    assert answer["status"] == "insufficient_evidence" and answer["citations"] == [] and answer["reason"]


def test_model_engine_unavailable(client, alice, project):
    strict = client.post(f"{API}/projects/{project}/answers",
                         json={"question": "How does dense retrieval encode passages?", "engine": "llm", "fallback": False},
                         headers=alice).json()
    assert strict["status"] == "model_unavailable" and strict["warnings"]
    fallback = client.post(f"{API}/projects/{project}/answers",
                           json={"question": "How does dense retrieval encode passages?", "engine": "paperqa"}, headers=alice).json()
    assert fallback["status"] == "answered" and fallback["generator"] == "extractive_fallback"


def test_comparison_and_review(client, alice, project):
    docs = client.get(f"{API}/projects/{project}/documents", headers=alice).json()
    ids = [d["id"] for d in docs]
    comparison = client.post(f"{API}/projects/{project}/comparisons",
                             json={"claim": "Dense retrievers outperform BM25 for passage retrieval.", "document_ids": ids},
                             headers=alice).json()
    labels = {p["title"].split()[0]: p["label"] for p in comparison["papers"]}
    assert labels["Dense"] == "support"
    assert labels["Revisiting"] in {"refute", "conditional_refute"}
    assert comparison["conflict"]["level"] in {"mild", "moderate", "high"}
    assert "观点比较报告" in comparison["report"]
    assert client.get(f"{API}/projects/{project}/comparisons/{comparison['id']}", headers=alice).status_code == 200
    review = client.post(f"{API}/projects/{project}/reviews", json={"k": 2}, headers=alice).json()
    assert len(review["topics"]) == 2 and review["corpus_by_year"] == {"2020": 1, "2021": 1, "2023": 1, "2024": 1}
    assert "## 参考来源" in review["draft"] and review["sources"]
    saved = client.put(f"{API}/projects/{project}/reviews/{review['id']}/draft", json={"draft": "edited"}, headers=alice)
    assert saved.status_code == 200
    assert client.get(f"{API}/projects/{project}/reviews/{review['id']}", headers=alice).json()["draft"] == "edited"


def test_delete_removes_from_retrieval_but_keeps_snapshot(client, alice):
    project_id = client.post(f"{API}/projects", json={"name": "delete"}, headers=alice).json()["id"]
    files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
    client.post(f"{API}/projects/{project_id}/documents", files=files, headers=alice)
    answer = client.post(f"{API}/projects/{project_id}/answers", json={"question": "What are in-batch negatives in dual encoder training?"},
                         headers=alice).json()
    cited = answer["citations"][0]
    client.delete(f"{API}/projects/{project_id}/documents/{cited['document_id']}", headers=alice)
    results = client.post(f"{API}/projects/{project_id}/search", json={"query": "in-batch negatives dual encoder"}, headers=alice).json()
    assert cited["document_id"] not in {r["document_id"] for r in results["results"]}
    evidence = client.get(f"{API}/projects/{project_id}/evidence/{cited['id']}", headers=alice).json()
    assert evidence["excerpt"] == cited["excerpt"] and not evidence["document_available"]
    assert not evidence["verification"]["verified"]


def test_delete_project_removes_citations_and_knowledge(client, alice):
    project_id = client.post(f"{API}/projects", json={"name": "delete-full"}, headers=alice).json()["id"]
    files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
    client.post(f"{API}/projects/{project_id}/documents", files=files, headers=alice)
    answer = client.post(f"{API}/projects/{project_id}/answers",
                         json={"question": "What are in-batch negatives in dual encoder training?"},
                         headers=alice).json()
    assert answer["citations"]
    assert client.get(f"{API}/projects/{project_id}/graph", headers=alice).status_code == 200
    from app.config import settings
    semantic_files = [settings.vector_dir / f"semantic-{project_id}-{s}.npz" for s in ("fixed", "structural")]
    for path in semantic_files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"stale")
    response = client.delete(f"{API}/projects/{project_id}", headers=alice)
    assert response.status_code == 200, response.text
    assert not any(path.exists() for path in semantic_files)
    assert client.get(f"{API}/projects/{project_id}", headers=alice).status_code == 404
    assert client.post(f"{API}/projects/{project_id}/search", json={"query": "in-batch negatives"}, headers=alice).status_code == 404


def test_delete_conversation_with_citations(client, alice):
    project_id = client.post(f"{API}/projects", json={"name": "conversation-delete"}, headers=alice).json()["id"]
    files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
    client.post(f"{API}/projects/{project_id}/documents", files=files, headers=alice)
    answer = client.post(f"{API}/projects/{project_id}/answers",
                         json={"question": "What are in-batch negatives in dual encoder training?"},
                         headers=alice).json()
    assert answer["citations"] and answer["conversation_id"]
    conversation_id = answer["conversation_id"]
    assert client.delete(f"{API}/projects/{project_id}/conversations/{conversation_id}", headers=alice).status_code == 200
    assert client.get(f"{API}/projects/{project_id}/conversations/{conversation_id}", headers=alice).status_code == 404


def test_pdf_page_citation(client, alice):
    if not DPR.is_file():
        import pytest
        pytest.skip("demo PDF not downloaded")
    project_id = client.post(f"{API}/projects", json={"name": "pdf"}, headers=alice).json()["id"]
    client.post(f"{API}/projects/{project_id}/documents", files=[("files", ("dpr.pdf", DPR.read_bytes(), "application/pdf"))], headers=alice)
    docs = client.get(f"{API}/projects/{project_id}/documents", headers=alice).json()
    assert docs[0]["status"] == "indexed" and docs[0]["pages"] == 13 and docs[0]["location_unit"] == "pdf_page"
    assert client.get(f"{API}/projects/{project_id}/documents/{docs[0]['id']}/pages/99", headers=alice).status_code == 404
    pdf = client.get(f"{API}/projects/{project_id}/documents/{docs[0]['id']}/file", headers=alice)
    assert pdf.content.startswith(b"%PDF")


def test_evaluation_results_endpoint(client, alice):
    response = client.get(f"{API}/evaluation/runs/latest", headers=alice)
    assert response.status_code in {200, 404}
    assert client.get(f"{API}/evaluation/runs/..%2Fsecret", headers=alice).status_code in {400, 404}
    assert client.post(f"{API}/evaluation/runs", headers=alice).status_code == 403
    assert Path(ROOT / "data/evaluation/retrieval_queries.json").is_file()
