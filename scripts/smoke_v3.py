"""Live end-to-end DeepSeek smoke test on a designated development project."""
import argparse
import json
import sys
import time
from pathlib import Path
import httpx

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.config import settings

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--base",default="http://127.0.0.1:8010")
    parser.add_argument("--project",type=int,default=2)
    args=parser.parse_args()
    client=httpx.Client(base_url=args.base+"/api/v1", timeout=180)
    def request(method,path,**kwargs):
        response=client.request(method,path,**kwargs)
        response.raise_for_status()
        return response.json()
    token=request("POST","/auth/login",json={"email":settings.demo_email,"password":settings.demo_password})["token"]
    client.headers["Authorization"]="Bearer "+token
    info=request("GET","/system")
    assert info["engines"]["llm"],info
    base=f"/projects/{args.project}"
    docs=request("GET",base+"/documents")
    result={"status":"exploratory","model":info["llm_model"],"documents":len(docs),"pages":sum(d["pages"] for d in docs),"answers":[]}
    print("Live model",info["llm_model"],"docs",len(docs),flush=True)
    for q in [
        "KG2RAG 是怎样利用知识图谱进行文本块扩展和组织的？",
        "Compare HippoRAG and KG2RAG in terms of retrieval and graph use.",
        "LightRAG 如何进行增量更新？",
        "What did these papers establish about a novel vaccine for malaria in penguins?"
    ]:
        began=time.monotonic()
        answer=request("POST",base+"/answers",json={"question":q,"engine":"llm","retrieval_method":"evidence","fallback":False})
        assert answer["status"]!="model_unavailable",answer.get("warnings")
        assert all(c["verified"] for c in answer["citations"]),answer["citations"]
        record={"question":q,"status":answer["status"],"generator":answer["generator"],"answer":answer["answer"],"citations":[{"title":c["document_title"],"page":c["page"],"verified":c["verified"],"excerpt":c["excerpt"]} for c in answer["citations"]],"config":answer["config"],"elapsed_ms":round(1000*(time.monotonic()-began))}
        result["answers"].append(record)
        print("QA",record["status"],len(record["citations"]),q,flush=True)
    target=next(d for d in docs if "Knowledge Graph-Guided" in d["title"])
    graph=request("POST",base+"/graph/search",json={"question":"KG2RAG knowledge graph chunk expansion","node_ids":[]})
    result["graph_search"]={"results":len(graph["retrieval"]["results"]),"visited":graph["scope"].get("visited_edges",0)}
    job=request("POST",base+"/knowledge/ingest",json={"document_ids":[target["id"]]})
    job_id=job.get("id") or job.get("job_id")
    for _ in range(90):
        status=request("GET",base+"/knowledge/jobs")
        current=next(j for j in status if j["id"]==job_id)
        if current["state"] in ("completed","failed","cancelled"):
            break
        time.sleep(2)
    proposals=request("GET",base+"/knowledge/proposals")
    selected=[p for p in proposals if p.get("job_id")==job_id]
    result["knowledge_job"]={"id":job_id,"state":current["state"],"proposals":len(selected),"items":[{"id":p["id"],"payload":p.get("payload"),"evidence":p.get("evidence")} for p in selected]}
    print("Knowledge extraction",current["state"],len(selected),flush=True)
    out=ROOT/"data/dev_v2/v3-deepseek-smoke.json"
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    assert current["state"]=="completed" and selected, result["knowledge_job"]
    print("Saved",out,flush=True)

if __name__=="__main__":
    main()
