"""Install pinned tokenizer data for Qwen and optionally BGE."""

import argparse
import os
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from tokenizers import Tokenizer

from app.services.rag_chunking import TOKENIZER_PATH, TOKENIZER_REVISION
from app.services.rag_reranking import BGE_TOKENIZER_PATH, BGE_TOKENIZER_REVISION

URL = (
    f"https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/resolve/{TOKENIZER_REVISION}/tokenizer.json"
)
SHA256 = "def76fb086971c7867b829c23a26261e38d9d74e02139253b38aeb9df8b4b50a"
BGE_URL = (
    f"https://huggingface.co/BAAI/bge-reranker-base/resolve/{BGE_TOKENIZER_REVISION}/tokenizer.json"
)
BGE_SHA256 = "9eb652ac4e40cc093272bbbe0f55d521cf67570060227109b5cdc20945a4489e"


def valid(path: Path, sha256: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as asset:
        return file_digest(asset, "sha256").hexdigest() == sha256


def install(name: str, path: Path, url: str, sha256: str) -> None:
    if valid(path, sha256):
        print(f"Pinned {name} tokenizer is installed.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=60) as response:
                response.raise_for_status()
                for data in response.iter_bytes():
                    temporary.write(data)
            temporary.close()
            if not valid(Path(temporary.name), sha256):
                raise RuntimeError(f"{name} tokenizer checksum mismatch")
            Tokenizer.from_file(temporary.name)
            os.replace(temporary.name, path)
        finally:
            temporary.close()
            Path(temporary.name).unlink(missing_ok=True)
    print(f"Pinned {name} tokenizer installed.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reranker", action="store_true", help="Also install the BGE tokenizer.")
    args = parser.parse_args()
    install("Qwen", TOKENIZER_PATH, URL, SHA256)
    if args.reranker:
        install("BGE", BGE_TOKENIZER_PATH, BGE_URL, BGE_SHA256)


if __name__ == "__main__":
    main()
