"""Model adapters. The application never depends on an upstream answer format: every engine returns
statements that reference evidence ids from the candidate set built by our own retrieval, and the
server re-checks those ids and the cited text before anything is shown.

* `llm`     - any OpenAI-compatible chat endpoint (Ollama, vLLM, DeepSeek, OpenAI ...), configured in `.env`.
* `paperqa` - PaperQA2 running in its own virtual environment (`PAPERQA_PYTHON`), called as a subprocess
              because its dependency set conflicts with the application's pinned `pypdf`.
"""


class ModelUnavailable(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message
