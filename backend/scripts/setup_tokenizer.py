"""Install the public Qwen tokenizer asset without downloading model weights."""

import os
from hashlib import file_digest
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from tokenizers import Tokenizer

from app.services.rag_chunking import TOKENIZER_PATH, TOKENIZER_REVISION

URL = (
    f"https://huggingface.co/Qwen/Qwen3-Embedding-0.6B/resolve/{TOKENIZER_REVISION}/tokenizer.json"
)
SHA256 = "def76fb086971c7867b829c23a26261e38d9d74e02139253b38aeb9df8b4b50a"


def valid(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as asset:
        return file_digest(asset, "sha256").hexdigest() == SHA256


def main() -> None:
    if valid(TOKENIZER_PATH):
        print("Pinned Qwen tokenizer is installed.")
        return
    TOKENIZER_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=TOKENIZER_PATH.parent, delete=False) as temporary:
        try:
            with httpx.stream("GET", URL, follow_redirects=True, timeout=60) as response:
                response.raise_for_status()
                for data in response.iter_bytes():
                    temporary.write(data)
            temporary.close()
            if not valid(Path(temporary.name)):
                raise RuntimeError("Qwen tokenizer checksum mismatch")
            Tokenizer.from_file(temporary.name)
            os.replace(temporary.name, TOKENIZER_PATH)
        finally:
            temporary.close()
            Path(temporary.name).unlink(missing_ok=True)
    print("Pinned Qwen tokenizer installed.")


if __name__ == "__main__":
    main()
