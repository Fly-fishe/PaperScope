"""Exploratory document-level pilot. New hand-authored questions, no frozen test split."""
from __future__ import annotations
import argparse
import json
from math import log2
from pathlib import Path
from statistics import mean
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app import db
from app.services import retrieval, wiki_search, evidence_search

# Gold source keys are design labels for development, based on the papers' methods.
# They are not human-verified paragraph-level gold labels.
CASES = [
 ("fact","How does KG2RAG expand and organize a set of semantically retrieved chunks?",["acl-2025.naacl-long.449"]),
 ("fact","How does LightRAG handle incremental knowledge updates?",["acl-2025.findings-emnlp.568"]),
 ("fact","How does RAPTOR construct a tree of recursive summaries?",["arxiv-2401.18059"]),
 ("fact","What is the role of personalized PageRank in HippoRAG?",["arxiv-2405.14831"]),
 ("fact","What is the purpose of reflection tokens in Self-RAG?",["arxiv-2310.11511"]),
 ("fact","How does adaptive RAG select retrieval strategies by question complexity?",["arxiv-2403.14403"]),
 ("fact","How does corrective retrieval augmented generation use a retrieval evaluator?",["arxiv-2401.15884"]),
 ("fact","Which benchmark collects information-seeking questions and evidence anchored in research papers?",["acl-2021.naacl-main.365"]),
 ("fact","What are the multilingual, multifunctional retrieval capabilities of BGE M3 embedding?",["acl-2024.findings-acl.137"]),
 ("fact","How is clinical evidence inference structured by intervention comparator and outcome?",["acl-2020.bionlp-1.13"]),
 ("paraphrase","Which retrieval method learns representations without supervised relevance labels using contrastive learning?",["arxiv-2112.09118"]),
 ("fact","What does Lost in the Middle report about the position of relevant information in long contexts?",["lost-in-the-middle"]),
 ("comparison","Compare the graph construction and retrieval methods in KG2RAG and LightRAG.",["acl-2025.naacl-long.449","acl-2025.findings-emnlp.568"]),
 ("comparison","Compare retrieval adaptation in Self-RAG and Adaptive-RAG.",["arxiv-2310.11511","arxiv-2403.14403"]),
 ("comparison","Compare HippoRAG and RAPTOR in terms of graph associations and hierarchical summaries.",["arxiv-2405.14831","arxiv-2401.18059"]),
 ("comparison","Compare SciFact and SciFact-Open in terms of scientific claim verification and open-domain search.",["acl-2020.emnlp-main.609","acl-2022.findings-emnlp.347"]),
 ("comparison","What are differences between OpenScholar and PaperQA2 for scientific literature synthesis?",["arxiv-2411.14199","arxiv-2409.13740"]),
 ("comparison","Compare the late interaction architectures of ColBERT and ColBERTv2 including storage efficiency.",["arxiv-2004.12832","colbertv2"]),
 ("comparison","How do HyDE and Query2doc use language models for zero-shot retrieval and query expansion?",["hyde","query2doc"]),
 ("comparison","Compare QASPER and PeerQA as scientific question answering datasets.",["acl-2021.naacl-main.365","acl-2025.naacl-long.22"]),
 ("multi","How do HippoRAG 2 and LightRAG address continual learning and knowledge updates?",["arxiv-2502.14802","acl-2025.findings-emnlp.568"]),
 ("multi","What can be learned about retrieval granularity from Dense X Retrieval and RAPTOR?",["dense-x","arxiv-2401.18059"]),
]

def scores(rows, gold, id_to_key):
    keys=[id_to_key[r["document_id"]] for r in rows]
    seen=set()
    gain=0.
    rank=0
    for i,key in enumerate(keys,1):
        if key in gold and key not in seen:
            gain+=1/log2(i+1)
            if not rank: rank=i
        seen.add(key)
    ideal=sum(1/log2(i+1) for i in range(1,min(10,len(gold))+1))
    return {"recall5":len(set(keys[:5])&gold)/len(gold),"coverage10":len(set(keys[:10])&gold)/len(gold),
            "all10":float(gold<=set(keys[:10])),"ndcg10":gain/ideal,"mrr":1/rank if rank else 0.,
            "unique_documents":len(set(keys)),"estimated_tokens":sum((len(r["text"])+3)//4 for r in rows),"keys":keys}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--project",type=int,default=2)
    p.add_argument("--semantic",action="store_true")
    args=p.parse_args()
    methods={
        "bm25":lambda c,q:retrieval.retrieve(c,args.project,q,retrieval.Options(method="bm25",k=10,dedupe_pages=False)),
        "lsa":lambda c,q:retrieval.retrieve(c,args.project,q,retrieval.Options(method="dense",k=10,dedupe_pages=False)),
        "dynamic":lambda c,q:retrieval.retrieve(c,args.project,q,retrieval.Options(method="dynamic",k=10,dedupe_pages=False)),
        "legacy_wiki":lambda c,q:wiki_search.integrated_search(c,args.project,q,k=10),
    }
    for name,settings in [("evidence",{}),("no_wiki",{"use_wiki":False}),("no_graph",{"use_graph":False}),
                          ("fixed_graph_weights",{"query_weight":False}),("no_identity",{"deduplicate":False}),
                          ("no_coverage",{"coverage_select":False}),("always_graph",{"adaptive":False})]:
        methods[name]=lambda c,q,s=settings:evidence_search.search(c,args.project,q,k=10,query_mode="rules",**s)
    if args.semantic:
        methods={"semantic":lambda c,q:retrieval.retrieve(c,args.project,q,retrieval.Options(method="semantic",k=10,dedupe_pages=False)),
                 "evidence_semantic":lambda c,q:evidence_search.search(c,args.project,q,k=10,query_mode="rules",base_method="semantic")}
    with db.session() as c:
        docs=db.rows(c,"SELECT id,source_key,title,sha256,pages FROM documents WHERE project_id=? AND status='indexed' AND deleted_at IS NULL",(args.project,))
        id_to_key={x["id"]:x["source_key"] for x in docs}
        assert all(set(gold)<=set(id_to_key.values()) for _,_,gold in CASES)
        results={}
        for name,fn in methods.items():
            details=[]
            for i,(kind,q,gold) in enumerate(CASES):
                start=time.perf_counter()
                result=fn(c,q)
                c.commit()
                row=scores(result["results"],set(gold),id_to_key)
                row.update({"question":q,"kind":kind,"gold":gold,"elapsed_ms":round((time.perf_counter()-start)*1000,1)})
                details.append(row)
                if args.semantic: print(name,i+1,"/",len(CASES),flush=True)
            summary={key:round(mean(x[key] for x in details),4) for key in ("recall5","coverage10","all10","ndcg10","mrr","unique_documents","estimated_tokens","elapsed_ms")}
            multi=[x for x in details if x["kind"] in ("comparison","multi")]
            summary["multi_coverage10"]=round(mean(x["coverage10"] for x in multi),4)
            summary["multi_all10"]=round(mean(x["all10"] for x in multi),4)
            results[name]={"summary":summary,"details":details}
            print(name,summary,flush=True)
        out=ROOT/"data/dev_v2"/("v3-semantic-pilot.json" if args.semantic else "v3-retrieval-pilot.json")
        out.write_text(json.dumps({"status":"exploratory","annotation":"developer-authored document-level labels; not independently verified evidence spans","questions":len(CASES),"budget":{"final_chunks":10,"candidate_evidence":30},"corpus":docs,"methods":results},ensure_ascii=False,indent=2),encoding="utf-8")
        print(out,flush=True)
if __name__=="__main__":
    main()
