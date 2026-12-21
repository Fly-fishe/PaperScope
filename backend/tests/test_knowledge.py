import io
import zipfile


def test_graph_wiki_reading_flow(client, alice, bob, project):
    base = f"/api/v1/projects/{project}"
    graph = client.get(base + "/graph", headers=alice).json()
    assert len([n for n in graph["nodes"] if n["kind"] == "paper"]) == 4
    outsider = client.post(
        "/api/v1/auth/register",
        json={"username": "outsider", "email": "outsider@example.test", "password": "example-password"},
    ).json()["token"]
    assert client.get(base + "/graph", headers={"Authorization": "Bearer " + outsider}).status_code == 404
    paper = next(n for n in graph["nodes"] if n["kind"] == "paper")
    a = client.post(
        base + "/wiki/pages",
        headers=alice,
        json={"title": "Evidence method", "kind": "method", "description": "test concept"},
    ).json()
    b = client.post(
        base + "/wiki/pages", headers=alice, json={"title": "Cross-document concept", "kind": "topic"}
    ).json()
    text = f"# {a['title']}\n\n[[{b['id']}|Cross-document concept]]"
    edit = client.patch(
        base + f"/wiki/pages/{a['id']}",
        headers=alice,
        json={"title": a["title"], "markdown": text, "base_revision": a["revision"]},
    )
    assert edit.status_code == 200, edit.text
    assert (
        client.patch(
            base + f"/wiki/pages/{a['id']}",
            headers=alice,
            json={"title": a["title"], "markdown": "stale", "base_revision": a["revision"]},
        ).status_code
        == 409
    )
    backlinks = client.get(base + f"/wiki/pages/{b['id']}", headers=alice).json()["backlinks"]
    assert any(x["id"] == a["id"] for x in backlinks)
    local = client.get(base + f"/graph?seed={a['node_id']}", headers=alice).json()
    assert any(e["relation"] == "WIKI_LINK" for e in local["edges"])
    rename = client.patch(
        base + f"/wiki/pages/{b['id']}",
        headers=alice,
        json={"title": "Renamed concept", "markdown": b["markdown"], "base_revision": b["revision"]},
    )
    assert rename.status_code == 200
    assert rename.json()["backlinks"]
    exported = client.get(base + "/wiki/export", headers=alice)
    assert exported.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exported.content)) as vault:
        assert "00-index.md" in vault.namelist()
        assert "manifest.json" in vault.namelist()
        assert any("Renamed concept" in n for n in vault.namelist())
    did = paper["document_id"]
    page = client.get(base + f"/documents/{did}/pages/1", headers=alice).json()
    excerpt = page["text"][:35]
    anchor = {"document_id": did, "page": 1, "char_start": 0, "char_end": len(excerpt), "excerpt": excerpt}
    relation = {
        "source_id": paper["id"],
        "target_id": a["node_id"],
        "relation": "USES_METHOD",
        "anchor": anchor,
        "note": "reviewed fixture",
    }
    edge = client.post(base + "/graph/edges", headers=alice, json=relation)
    assert edge.status_code == 201, edge.text
    assert edge.json()["evidence"]["verification"]["verified"]
    relation.pop("anchor")
    assert client.post(base + "/graph/edges", headers=alice, json=relation).status_code == 400
    note = client.post(base + f"/reader/{did}/notes", headers=alice, json={"body": "Reading note", "anchor": anchor})
    assert note.status_code == 201, note.text
    assert (
        client.put(base + f"/reader/{did}/progress", headers=alice, json={"page": 1, "favorite": True}).status_code
        == 200
    )
    reader = client.get(base + f"/reader/{did}", headers=alice).json()
    assert reader["state"]["favorite"]
    assert reader["notes"][0]["evidence"]["verification"]["verified"]
    assert client.post(
        base + "/graph/paths", headers=alice, json={"source": paper["id"], "target": b["node_id"], "hops": 4}
    ).json()["found"]
    scoped = client.post(
        base + "/graph/search", headers=alice, json={"question": "How does retrieval work?", "node_ids": [a["node_id"]]}
    ).json()
    assert did in scoped["scope"]["document_ids"]
    assert client.post(base + "/knowledge/ingest", headers=alice, json={"document_ids": [did]}).status_code == 409


def test_condition_comparison(client, alice, project):
    base = f"/api/v1/projects/{project}"
    left = {
        "task": "retrieval",
        "dataset": "A",
        "split": "train/test",
        "window": "20",
        "metric": "MRR",
        "comparator": "X",
        "polarity": "support",
    }
    right = {**left, "dataset": "B", "polarity": "refute"}
    assert (
        client.post(base + "/claims/compare", headers=alice, json={"left": left, "right": right}).json()[
            "applicability"
        ]
        == "different"
    )
    same = client.post(
        base + "/claims/compare", headers=alice, json={"left": left, "right": {**left, "polarity": "refute"}}
    ).json()
    assert same["relation"] == "conflict"
    assert (
        client.post(base + "/claims/compare", headers=alice, json={"left": {}, "right": {}}).json()["applicability"]
        == "unknown"
    )


def test_model_suggestion_review_with_stub(client, alice, project, monkeypatch):
    from dataclasses import replace
    from app.api import knowledge as api_module
    from app.config import settings

    base = f"/api/v1/projects/{project}"
    document = client.get(base + "/documents", headers=alice).json()[0]
    page = client.get(base + f"/documents/{document['id']}/pages/1", headers=alice).json()
    excerpt = page["text"][:55]
    monkeypatch.setattr(
        api_module, "settings", replace(settings, llm_base_url="http://stub.local/v1", llm_model="test-stub")
    )
    monkeypatch.setattr(
        api_module.llm,
        "chat_json",
        lambda *args, **kwargs: {
            "items": [
                {
                    "kind": "method",
                    "title": "Fixture candidate method",
                    "page": 1,
                    "excerpt": excerpt,
                    "condition": "test fixture",
                },
                {
                    "kind": "dataset",
                    "title": "Fake",
                    "page": 1,
                    "excerpt": "This sentence is not in the source document.",
                    "condition": "unknown",
                },
            ]
        },
    )
    job = client.post(base + "/knowledge/ingest", headers=alice, json={"document_ids": [document["id"]]})
    assert job.status_code == 202, job.text
    jobs = client.get(base + "/knowledge/jobs", headers=alice).json()
    assert jobs[0]["state"] == "completed"
    proposals = client.get(base + "/knowledge/proposals", headers=alice).json()
    pending = [p for p in proposals if p["state"] == "pending" and p["payload"]["title"] == "Fixture candidate method"]
    assert len(pending) == 1
    assert not any(p["payload"]["title"] == "Fake" for p in proposals)
    decision = client.post(
        base + f"/knowledge/proposals/{pending[0]['id']}/decision", headers=alice, json={"accept": True}
    )
    assert decision.status_code == 200, decision.text
    pages = client.get(base + "/wiki/pages", headers=alice).json()
    page_id = next(p["id"] for p in pages if p["title"] == "Fixture candidate method")
    wiki = client.get(base + f"/wiki/pages/{page_id}", headers=alice).json()
    assert excerpt in wiki["markdown"] and wiki["links"]


def test_review_revision_and_bibtex(client, alice, project):
    base = f"/api/v1/projects/{project}"
    generated = client.post(base + "/reviews", headers=alice, json={})
    assert generated.status_code == 200, generated.text
    review = generated.json()
    draft = review["draft"] + "\n\n## Manual revision\n"
    saved = client.put(
        base + f"/reviews/{review['id']}/draft", headers=alice, json={"draft": draft, "base_revision": 1}
    )
    assert saved.status_code == 200 and saved.json()["revision"] == 2
    conflict = client.put(
        base + f"/reviews/{review['id']}/draft", headers=alice, json={"draft": "stale", "base_revision": 1}
    )
    assert conflict.status_code == 409
    history = client.get(base + f"/reviews/{review['id']}/revisions", headers=alice).json()
    assert [r["revision"] for r in history] == [2, 1]
    assert history[0]["draft"] == draft
    bib = client.get(base + f"/reviews/{review['id']}/bibtex", headers=alice)
    assert bib.status_code == 200 and "@misc{" in bib.text


def test_wiki_retrieval_update_loop(client, alice, bob, project):
    base = f"/api/v1/projects/{project}"
    w = client.post(
        base + "/wiki/pages",
        headers=alice,
        json={"title": "FUSIONQA topic", "kind": "topic", "description": "独创导航术语 fusionclosuretoken"},
    ).json()

    def search(q):
        r = client.post(base + "/search", headers=alice, json={"query": q, "method": "wiki", "k": 8})
        assert r.status_code == 200, r.text
        return r.json()

    r = search("fusionclosuretoken")
    assert any(x["id"] == w["id"] for x in r["wiki_results"])
    assert any(x["id"] == w["id"] for x in search("导航术语")["wiki_results"])
    doc = next(n for n in client.get(base + "/graph", headers=alice).json()["nodes"] if n["kind"] == "paper")
    raw = client.get(base + f"/documents/{doc['document_id']}/pages/1", headers=alice).json()["text"]
    anchor = {
        "document_id": doc["document_id"],
        "page": 1,
        "char_start": 0,
        "char_end": min(90, len(raw)),
        "excerpt": raw[:90],
    }
    payload = {"page_id": w["id"], "anchor": anchor, "note": "reviewedboundarymarker"}
    assert client.post(base + "/wiki/evidence-proposals", headers=bob, json=payload).status_code == 403
    p = client.post(base + "/wiki/evidence-proposals", headers=alice, json=payload)
    assert p.status_code == 201, p.text
    pid = p.json()["id"]
    assert client.post(base + "/wiki/evidence-proposals", headers=alice, json=payload).json()["duplicate"]
    before = search("reviewedboundarymarker")
    assert not any(x["id"] == w["id"] for x in before["wiki_results"])
    result = client.post(base + f"/knowledge/proposals/{pid}/decision", headers=alice, json={"accept": True})
    assert result.status_code == 200, result.text
    after = search("reviewedboundarymarker")
    assert any(x["id"] == w["id"] and x["revision"] == w["revision"] + 1 for x in after["wiki_results"])
    assert doc["document_id"] in after["graph_scope"]["document_ids"]
    assert any(h["document_id"] == doc["document_id"] for h in after["results"])
    graph = client.get(base + f"/graph?seed={w['node_id']}", headers=alice).json()
    assert any(e["anchor_id"] for e in graph["edges"] if e["relation"] == "RELATED_TO")
    current = client.get(base + f"/wiki/pages/{w['id']}", headers=alice).json()
    client.patch(
        base + f"/wiki/pages/{w['id']}",
        headers=alice,
        json={"title": current["title"], "markdown": "updated marker", "base_revision": current["revision"]},
    )
    assert not any(x["id"] == w["id"] for x in search("reviewedboundarymarker")["wiki_results"])
