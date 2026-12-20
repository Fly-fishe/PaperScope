"""Smoke-test PaperQA2 against PDFs and an existing local Ollama model."""

import argparse
import asyncio
from importlib.metadata import version
from pathlib import Path

from paperqa import Docs, Settings

from library import ROOT, manifest
from run import write_json


async def probe(model: str, output: Path, question: str) -> None:
    provider_model = f"ollama_chat/{model}"
    config = {"model_list": [{"model_name": provider_model, "litellm_params": {
        "model": provider_model, "api_base": "http://127.0.0.1:11434", "timeout": 35,
    }}]}
    settings = Settings(
        llm=provider_model, llm_config=config, summary_llm=provider_model, summary_llm_config=config,
        embedding="sparse", temperature=0.0,
        parsing={"use_doc_details": False, "multimodal": False},
        answer={"evidence_k": 3, "answer_max_sources": 2, "evidence_skip_summary": True,
                "evidence_relevance_score_cutoff": 0, "answer_length": "one concise sentence"},
    )
    docs = Docs()
    try:
        for entry in manifest():
            await docs.aadd(
                ROOT / "data/papers" / entry["file"], citation=f'{entry["title"]} ({entry["year"]}).',
                docname=entry["id"].capitalize(), settings=settings,
            )
    except Exception as error:
        raise RuntimeError(f"PaperQA2 indexing failed ({type(error).__name__})") from error
    result = {"paperqa_version": version("paper-qa"), "model": model, "embedding": "sparse",
              "documents": len(docs.docs), "chunks": len(docs.texts), "question": question}
    try:
        session = await asyncio.wait_for(docs.aquery(question, settings=settings), timeout=90)
        contexts = [{"chunk": item.text.name, "source": item.text.doc.citation} for item in session.contexts]
        result.update({"answer": session.answer, "formatted_answer": session.formatted_answer,
                       "retrieved_contexts": contexts,
                       "retrieved_chunk_names_in_answer": [item["chunk"] for item in contexts
                                                           if item["chunk"] in session.answer]})
    except Exception as error:
        result.update({"query_error": type(error).__name__})
        write_json(output, result)
        raise
    write_json(output, result)
    print(f"PaperQA2 indexed {result['documents']} documents and retrieved {len(contexts)} contexts. {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="gemma3:1b", help="Name of an existing local Ollama model")
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/paperqa_probe.json")
    parser.add_argument("--question", default="How does FLARE use low-confidence tokens during generation?")
    args = parser.parse_args()
    asyncio.run(probe(args.model, args.output, args.question))
