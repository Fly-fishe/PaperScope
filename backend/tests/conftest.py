import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
_TMP = Path(tempfile.mkdtemp(prefix="pra-test-"))
os.environ.update({"DATA_DIR": str(_TMP), "DB_PATH": str(_TMP / "test.sqlite3"), "LLM_BASE_URL": "", "LLM_MODEL": "",
                   "PAPERQA_PYTHON": "", "METADATA_LOOKUP": "false", "MAX_UPLOAD_MB": "5",
                   "FRONTEND_DIST": str(_TMP / "no-frontend")})
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

DOCS = {
    "dense.md": """# Dense retrieval with dual encoders

Published 2020.

## Abstract

Dense retrieval encodes questions and passages with two separate BERT encoders and ranks passages by the inner
product of their embeddings. Our dual encoder outperforms BM25 lexical matching by a large margin on open-domain
question answering benchmarks. Training uses in-batch negatives, which makes every other passage in the batch a
negative example for the question.

## Conclusion

We show that a dual encoder trained on question and passage pairs is an effective retriever for open-domain
question answering. Future work should study how dual encoders transfer to new domains without labeled data.
""",
    "sparse.md": """# Revisiting lexical BM25 baselines

Published 2021.

## Abstract

Lexical BM25 matching remains a strong baseline for passage retrieval. In zero-shot settings on out-of-domain
collections, BM25 often outperforms dense retrievers that were trained on a single dataset. Dense retrievers fail
to generalize when the vocabulary of the target domain differs from the training data.

## Conclusion

We find that BM25 is robust across domains, although dense retrievers can be better in-domain.
""",
    "rag.md": """# Retrieval augmented generation for language models

Published 2023.

## Abstract

Retrieval augmented generation prepends retrieved documents to the input of a language model. Adding retrieved
documents improves factual accuracy on knowledge intensive tasks. However, adding too many documents can degrade
performance because the language model struggles to use information in the middle of long contexts.

## Limitations

Our study is limited to English Wikipedia; future work should evaluate other corpora and languages.
""",
    "context.md": """# How language models use long contexts

Published 2024.

## Abstract

Language models do not robustly use information in long input contexts. Performance degrades when relevant
documents are placed in the middle of the context, and adding more retrieved documents does not always improve
accuracy. Retrieval augmented generation therefore needs careful selection of a few relevant passages.

## Conclusion

We show that position of evidence matters and leave better context selection to future research.
""",
}


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
    shutil.rmtree(_TMP, ignore_errors=True)


def register(client, name: str) -> dict:
    response = client.post("/api/v1/auth/register", json={"username": name, "email": f"{name}@test.local", "password": "password123"})
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


@pytest.fixture(scope="session")
def alice(client):
    return register(client, "alice")


@pytest.fixture(scope="session")
def bob(client):
    return register(client, "bob")


@pytest.fixture(scope="session")
def project(client, alice):
    """A project with the four markdown documents indexed."""
    project_id = client.post("/api/v1/projects", json={"name": "test"}, headers=alice).json()["id"]
    files = [("files", (name, text.encode(), "text/markdown")) for name, text in DOCS.items()]
    response = client.post(f"/api/v1/projects/{project_id}/documents", files=files, headers=alice)
    assert response.status_code == 202, response.text
    assert len(response.json()["accepted"]) == 4
    return project_id
