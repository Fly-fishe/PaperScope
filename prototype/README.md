# Scientific literature prototype

The command-line prototype indexes local PDFs and returns ranked pages, an extractive answer with a verifiable page citation, two curated paper comparisons, and a small topic-by-year summary. It runs without model credentials. The main project plan describes the larger PaperQA2 application.

## Run it

Use Python 3.11 or newer with SQLite FTS5. Create a virtual environment and install `requirements.txt`. `fetch_demo_papers.py` downloads the three demonstration PDFs to `data/papers/` and verifies their SHA-256 checksums. The manifest records titles, years, and source links for the [DPR paper](https://aclanthology.org/2020.emnlp-main.550/), [ColBERTv2 paper](https://aclanthology.org/2022.naacl-main.272/), and [FLARE paper](https://aclanthology.org/2023.emnlp-main.495/).

From this directory, run:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python fetch_demo_papers.py
.venv/bin/python run.py demo --output evidence/reproduced
.venv/bin/python run.py --index evidence/reproduced/library.sqlite3 search 'What residual compression does ColBERTv2 introduce?'
.venv/bin/python run.py --index evidence/reproduced/library.sqlite3 ask 'How does FLARE use an upcoming sentence and low-confidence tokens to retrieve documents?'
.venv/bin/python run.py --index evidence/reproduced/library.sqlite3 compare
.venv/bin/python run.py --index evidence/reproduced/library.sqlite3 trends
```

Use `python run.py --papers /path/to/pdfs index` to index a different collection. To keep additional indices separate, pass `--index /path/to/library.sqlite3` before the subcommand. Pass the same `--papers` path on `ask` so that the citation checker can reopen the original PDF. The bundled `demo` fixtures, comparison cards and topic tags are specific to the three demonstration papers.

## Evidence from the 14 December checkpoint

| Module owner | Prototype output | Run record |
| --- | --- | --- |
| ZhiLin Han · M1 | 3 PDFs, 57 pages, 449 searchable passages | [Ingestion log](evidence/m1_ingestion.json) |
| Jiexian Yao · M2 | BM25 ranked the annotated page first for 3 of 3 demonstration queries | [Ranked pages](evidence/m2_retrieval.json) |
| Yan Li · M3 | 3 extractive answers, 3 excerpts rechecked against the PDFs, and 1 out-of-corpus abstention | [Answers and citations](evidence/m3_answers.json) |
| TianYi Xu · M4 | 2 curated comparison cards with 4 source excerpts checked against the PDFs | [Comparison cards](evidence/m4_comparisons.json) |
| XinYu Xia · M5 | Year-by-year counts and shares for manual topic tags over the three-paper corpus | [Trend output](evidence/m5_trends.json) |

The three labelled questions are pipeline checks. The baseline abstained on two in-domain paraphrases and one question with an unsupported premise in a separate [diagnostic run](evidence/retrieval_diagnostics.json). PDF page numbers are one-based positions in the original files. Citation verification reopens the PDF and checks its content hash and the excerpt's offset in normalized text. The baseline uses lexical matching and a coverage threshold for abstention. Multi-source synthesis with verified citations, semantic retrieval, automatic contradiction detection, topic clustering and a browser interface remain to be implemented.

## PaperQA2 local model check

The optional [PaperQA2](https://github.com/Future-House/paper-qa) check ran with `paper-qa==2026.8.12`, sparse embeddings, and an existing local Ollama `gemma3:1b` model. PaperQA2 indexed all three PDFs into 51 chunks and produced answers for two phrasings of a FLARE question. Both lacked citations to the retrieved chunks. The checked page citations above come from the extractive path. See the [first run](evidence/paperqa_probe.json) and [second run](evidence/paperqa_probe_precise.json).

To rerun this check, keep the PaperQA2 dependencies in a separate virtual environment because it has its own `pypdf` dependency. Start Ollama with an existing model and run the following from this directory:

```sh
python3 -m venv .venv-paperqa
.venv-paperqa/bin/python -m pip install 'paper-qa==2026.8.12'
LITELLM_LOCAL_MODEL_COST_MAP=True .venv-paperqa/bin/python paperqa_probe.py --model gemma3:1b
```
