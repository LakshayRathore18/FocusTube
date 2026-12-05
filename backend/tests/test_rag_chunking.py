import pytest
from pydantic import ValidationError

from app.config import Settings
from app.services.rag_chunking import chunks, token_count


@pytest.mark.parametrize(
    "text",
    [
        "English sentences include spaces. " * 60,
        "प्रकाश संश्लेषण पौधों में होता है। इसमें प्रकाश ऊर्जा लगती है॥ " * 60,
        "Python mein variables values store करते हैं। " * 60,
        "a" * 10000,
        "🤷🏽‍♀️𐍈" * 150,
        "before" + (" " * 20000) + "after",
    ],
)
@pytest.mark.parametrize("size,overlap", [(64, 8), (4, 3), (32, 0)])
def test_budget_offsets_overlap_and_unbroken_coverage(text, size, overlap):
    previous_end = 0
    for start, end, passage in chunks(text, size, overlap):
        assert start <= previous_end < end <= len(text)
        assert passage == text[start:end]
        assert token_count(passage) <= size
        assert token_count(text[start:previous_end]) <= overlap
        previous_end = end
    assert previous_end == len(text)


@pytest.mark.parametrize("text", ["", " \r\n\t"])
def test_empty_transcript(text):
    assert chunks(text, 512, 64) == []


def test_short_transcript_keeps_original_edges():
    text = "  नमस्ते! Hello.\n"
    assert chunks(text, 512, 64) == [(0, len(text), text)]


@pytest.mark.parametrize("ending", [" is important. ", " है।", " helps.\r\n\r\n"])
def test_sentence_and_paragraph_boundaries(ending):
    first = "test" + " test" * 21 + ending
    text = first + "another topic continues with no punctuation " * 30
    budget = token_count(first) + 5
    passages = chunks(text, budget, 4)
    assert passages[0] == (0, len(first), first)
    assert token_count(text[passages[1][0] : passages[0][1]]) == 4


@pytest.mark.parametrize("size,overlap", [(3, 0), (8192, 0), (512, -1), (64, 64), (64, 65)])
def test_configuration_constraints(size, overlap):
    with pytest.raises(ValidationError):
        Settings(rag_chunk_size_tokens=size, rag_chunk_overlap_tokens=overlap, _env_file=None)
