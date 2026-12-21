"""Regression checks for evidence identity and source-dependent Wiki retrieval."""
from app.algorithms import provenance, conditions
from app.algorithms.evidence_selection import coverage, select


def test_exact_source_identity_keeps_distinct_spans():
    first = dict(document_id=1,page=2,char_start=0,char_end=10,text="same facts",final_score=.2)
    second = dict(first,char_start=12,char_end=22,final_score=.4)
    for item in (first, second):
        item["evidence_id"] = provenance.identity(item, "v1")
    assert len(provenance.unique_evidence([first,dict(first,final_score=.9),second])) == 2
    assert provenance.unique_evidence([first,dict(first,final_score=.9)])[0]["final_score"] == .9
    assert provenance.identity(first,"v1") != provenance.identity(first,"v2")


def test_coverage_selection_and_conditions():
    slots = [{"id":"A","weight":1.},{"id":"B","weight":1.}]
    a = dict(chunk_id=1,document_id=1,final_score=.82,estimated_tokens=100,requirement_scores={"A":1.,"B":0.})
    b = dict(a,chunk_id=2,final_score=.81)
    c = dict(a,chunk_id=3,document_id=2,final_score=.75,requirement_scores={"A":0.,"B":1.})
    chosen, scores, tokens = select([a,b,c], slots, 2, 200)
    assert [r["chunk_id"] for r in chosen] == [1,3]
    assert scores == {"A":1.,"B":1.} and tokens == 200
    l = dict(task="qa",dataset="D",split="test",window="512",metric="Mean Reciprocal Rank",comparator="BM25",polarity="support")
    assert conditions.compare(l,dict(l,metric="MRR",polarity="refute"))["relation"]=="conflict"
    assert conditions.compare(l,dict(l,metric="unknown",polarity="refute"))["relation"]=="unknown"


def test_evidence_api_and_dependency_invalidation(client,alice):
    p = client.post("/api/v1/projects",headers=alice,json={"name":"source-dependency regression"}).json()
    base = f"/api/v1/projects/{p['id']}"
    response = client.post(base+"/documents",headers=alice,files=[("files",("one.md",b"# Retrieval\n\nFresh evidence on dense retrieval under zero-shot conditions.\n","text/markdown"))])
    assert response.status_code==202,response.text
    document = client.get(base+"/documents",headers=alice).json()[0]
    did = document["id"]
    raw = client.get(base+f"/documents/{did}/pages/1",headers=alice).json()["text"]
    w = client.post(base+"/wiki/pages",headers=alice,json={"title":"Test dependency","kind":"topic"}).json()
    payload = {"page_id":w["id"],"anchor":{"document_id":did,"page":1,"char_start":0,"char_end":len(raw),"excerpt":raw},"note":"validdependencymarker"}
    proposal = client.post(base+"/wiki/evidence-proposals",headers=alice,json=payload).json()
    assert client.post(base+f"/knowledge/proposals/{proposal['id']}/decision",headers=alice,json={"accept":True}).status_code==200
    def search():
        out = client.post(base+"/search",headers=alice,json={"query":"validdependencymarker","method":"evidence","query_mode":"rules"})
        assert out.status_code==200,out.text
        return out.json()
    result = search()
    assert any(x["id"]==w["id"] for x in result["wiki_results"])
    assert result["evidence_trace"]["estimated_tokens"]<=result["evidence_trace"]["token_budget"]
    assert all(r["document_sha256"] and r["evidence_id"] for r in result["results"])
    assert client.delete(base+f"/documents/{did}",headers=alice).status_code==200
    after = search()
    assert not any(x["id"]==w["id"] for x in after["wiki_results"])
    page = client.get(base+f"/wiki/pages/{w['id']}",headers=alice).json()
    assert page["evidence_dependencies"][0]["status"]=="stale"
    assert "validdependencymarker" in page["markdown"]
