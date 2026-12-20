"""Download the exact public PDFs used by the demonstration."""

from hashlib import file_digest
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import Request, urlopen


DATA = Path(__file__).resolve().parent / "data"
MAX_PDF_BYTES = 20 * 1024 * 1024


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def fetch_one(paper: dict, directory: Path) -> None:
    name = paper["file"]
    if name != Path(name).name or not name.endswith(".pdf"):
        raise ValueError(f"Invalid filename in manifest: {name}")
    destination = directory / name
    expected = paper["sha256"]
    if destination.exists():
        if checksum(destination) != expected:
            raise ValueError(f"Existing {name} does not match the manifest. Move it aside before fetching.")
        print(f"Verified existing {name}")
        return

    request = Request(paper["pdf_url"], headers={"User-Agent": "CSIT998-research-demo/1.0"})
    temporary = None
    try:
        with urlopen(request, timeout=30) as response, NamedTemporaryFile(
            dir=directory, suffix=".part", delete=False
        ) as stream:
            temporary = Path(stream.name)
            size = 0
            while block := response.read(64 * 1024):
                size += len(block)
                if size > MAX_PDF_BYTES:
                    raise ValueError(f"Download exceeded the size limit for {name}")
                stream.write(block)
        if checksum(temporary) != expected:
            raise ValueError(f"Downloaded {name} does not match the manifest")
        if destination.exists():
            if checksum(destination) != expected:
                raise ValueError(f"{name} was created during the download with different content")
        else:
            temporary.replace(destination)
        print(f"Downloaded and verified {name}")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> None:
    directory = DATA / "papers"
    directory.mkdir(parents=True, exist_ok=True)
    for paper in json.loads((DATA / "papers.json").read_text(encoding="utf-8")):
        try:
            fetch_one(paper, directory)
        except (OSError, ValueError) as error:
            raise SystemExit(f"{paper['file']}: {error}") from error


if __name__ == "__main__":
    main()
