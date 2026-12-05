"""Split cached transcript text by Qwen token budget, preserving source offsets."""

import re
from functools import lru_cache
from pathlib import Path

from tokenizers import Tokenizer

from .rag_errors import RagError

TOKENIZER_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
TOKENIZER_PATH = (
    Path(__file__).resolve().parents[2]
    / ".cache"
    / "tokenizers"
    / f"qwen3-{TOKENIZER_REVISION}.json"
)
BOUNDARIES = (
    re.compile(r"\r?\n[^\S\r\n]*\r?\n\s*"),
    re.compile(r"(?:[.!?]+(?=\s|$)|[।॥。！？؟]+)\s*"),
    re.compile(r"\s+"),
)


@lru_cache(maxsize=1)
def tokenizer() -> Tokenizer:
    try:
        return Tokenizer.from_file(str(TOKENIZER_PATH))
    except Exception:
        raise RagError("embedding_tokenizer_unavailable") from None


def token_count(text: str) -> int:
    return len(tokenizer().encode(text, add_special_tokens=False).ids)


def chunk_end(text: str, start: int, size: int) -> int:
    # Tokenize bounded windows. Expand for highly compressible text (e.g. long spaces).
    length = size * 6
    while True:
        window = text[start : start + length]
        offsets = tokenizer().encode(window, add_special_tokens=False).offsets
        if len(offsets) > size:
            break
        if start + len(window) == len(text):
            return len(text)
        length *= 2

    # Byte-level BPE can assign multiple tokens to one Unicode character. Verify
    # the standalone slice because token counts can also change at either edge.
    end = offsets[size - 1][1]
    while token_count(window[:end]) > size:
        end -= 1
    end = max(end, 1)  # A single Unicode code point takes at most four byte tokens.
    preferred_start = min(offsets[size * 3 // 4][0], end)
    for pattern in BOUNDARIES:
        matches = list(pattern.finditer(window, preferred_start, end))
        if matches and token_count(window[: matches[-1].end()]) <= size:
            return start + matches[-1].end()
    return start + end


def overlap_start(passage: str, overlap: int) -> int:
    if not overlap:
        return len(passage)
    offsets = tokenizer().encode(passage, add_special_tokens=False).offsets
    start = max(1, offsets[-min(overlap, len(offsets))][0])
    while token_count(passage[start:]) > overlap:
        start += 1
    return start


def chunks(text: str, size: int, overlap: int) -> list[tuple[int, int, str]]:
    if not text.strip():
        return []
    result = []
    start = previous_end = 0
    while previous_end < len(text):
        end = chunk_end(text, start, size)
        if end <= previous_end:
            # A large overlap or an unusual token boundary can leave no room for new text.
            start = previous_end
            end = chunk_end(text, start, size)
        passage = text[start:end]
        result.append((start, end, passage))
        previous_end = end
        if end < len(text):
            start += overlap_start(passage, overlap)
    return result
