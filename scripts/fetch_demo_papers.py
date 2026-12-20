"""Download the 14 demonstration PDFs listed in data/demo_papers/manifest.json and verify SHA-256.

    python scripts/fetch_demo_papers.py

Extends prototype/fetch_demo_papers.py from three to fourteen ACL Anthology papers.
"""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen

DIRECTORY = Path(__file__).resolve().parents[1] / "data/demo_papers"
MAX_PDF_BYTES = 20 * 1024 * 1024


def fetch(paper: dict) -> str:
    name = paper["file"]
    if name != Path(name).name or not name.endswith(".pdf"):
        raise ValueError(f"Invalid filename in manifest: {name}")
    destination = DIRECTORY / name
    if destination.exists():
        if sha256(destination.read_bytes()).hexdigest() != paper["sha256"]:
            raise ValueError(f"Existing {name} does not match the manifest. Move it aside before fetching.")
        return f"Verified existing {name}"
    request = Request(paper["pdf_url"], headers={"User-Agent": "paper-research-assistant/1.0"})
    temporary = None
    try:
        with urlopen(request, timeout=60) as response, NamedTemporaryFile(dir=DIRECTORY, suffix=".part", delete=False) as stream:
            temporary = Path(stream.name)
            size = 0
            while block := response.read(64 * 1024):
                size += len(block)
                if size > MAX_PDF_BYTES:
                    raise ValueError(f"Download exceeded the size limit for {name}")
                stream.write(block)
        if sha256(temporary.read_bytes()).hexdigest() != paper["sha256"]:
            raise ValueError(f"Downloaded {name} does not match the manifest")
        temporary.replace(destination)
        return f"Downloaded and verified {name}"
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> None:
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    for paper in json.loads((DIRECTORY / "manifest.json").read_text(encoding="utf-8")):
        try:
            print(fetch(paper))
        except (OSError, ValueError) as error:
            raise SystemExit(f"{paper['file']}: {error}") from error


if __name__ == "__main__":
    main()
