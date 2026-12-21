"""Fetch optional local ONNX retrieval models at pinned Hub revisions."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
import httpx

ROOT = Path(__file__).resolve().parents[1] / "data" / "models"
MODELS = {"embed": "Xenova/bge-small-en-v1.5", "rerank": "Xenova/bge-reranker-base"}

def fetch(item):
    name, repo = item
    directory = ROOT / name
    directory.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        info = client.get("https://huggingface.co/api/models/" + repo + "?blobs=true")
        info.raise_for_status()
        meta = info.json()
        commit = meta["sha"]
        files = {}
        for remote, local in (("tokenizer.json", "tokenizer.json"), ("onnx/model_quantized.onnx", "model.onnx")):
            target = directory / local
            sibling = next(x for x in meta["siblings"] if x["rfilename"] == remote)
            digest = sibling.get("lfs", {}).get("sha256")
            if not target.exists() or (digest and sha256(target.read_bytes()).hexdigest() != digest):
                tmp = None
                try:
                    with client.stream("GET", f"https://huggingface.co/{repo}/resolve/{commit}/{remote}") as response:
                        response.raise_for_status()
                        with NamedTemporaryFile(dir=directory, delete=False) as f:
                            tmp = Path(f.name)
                            for block in response.iter_bytes():
                                f.write(block)
                    actual = sha256(tmp.read_bytes()).hexdigest()
                    if digest and actual != digest:
                        raise ValueError("checksum mismatch")
                    tmp.replace(target)
                finally:
                    if tmp is not None:
                        tmp.unlink(missing_ok=True)
            files[local] = sha256(target.read_bytes()).hexdigest()
            print(name, local, target.stat().st_size, flush=True)
        (directory / "manifest.json").write_text(json.dumps({"repo": repo, "revision": commit, "files": files}, indent=2), encoding="utf-8")

if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(fetch, MODELS.items()))
