"""Runs inside the separate PaperQA2 environment. Reads a JSON request on stdin, prints one JSON line.

Adapted from prototype/paperqa_probe.py (paper-qa==2026.8.12, sparse embeddings, local model).
"""

import asyncio
import json
import re
import sys

from paperqa import Docs, Settings


async def main() -> None:
    request = json.loads(sys.stdin.read())
    model = request["model"] or "gemma3:1b"
    provider_model = model if "/" in model else f"ollama_chat/{model}"
    config = {"model_list": [{"model_name": provider_model, "litellm_params": {
        "model": provider_model, "api_base": request["api_base"] or "http://127.0.0.1:11434", "timeout": 60}}]}
    settings = Settings(
        llm=provider_model, llm_config=config, summary_llm=provider_model, summary_llm_config=config,
        embedding="sparse", temperature=0.0, parsing={"use_doc_details": False, "multimodal": False},
        answer={"evidence_k": 5, "answer_max_sources": 3, "evidence_skip_summary": True,
                "evidence_relevance_score_cutoff": 0})
    docs = Docs()
    names = {}
    for item in request["files"]:
        name = f"Doc{item['document_id']}"
        names[name] = item["document_id"]
        await docs.aadd(item["path"], citation=item["citation"], docname=name, settings=settings)
    session = await docs.aquery(request["question"], settings=settings)
    contexts = []
    for context in session.contexts:
        chunk_name = context.text.name  # e.g. "Doc3 pages 4-5"
        doc_name = chunk_name.split(" ")[0]
        pages = [int(p) for p in re.findall(r"\d+", chunk_name.split("pages")[-1])] if "pages" in chunk_name else []
        contexts.append({"document_id": names.get(doc_name), "pages": pages, "name": chunk_name,
                         "cited": chunk_name in session.answer, "text": context.context})
    print(json.dumps({"answer": session.answer, "contexts": contexts}))


if __name__ == "__main__":
    asyncio.run(main())
