"""Text extraction and chunking for materials (issue #28). No services needed."""

from pathlib import Path

import pytest
from app.services.chunking import (
    CHUNK_WORDS,
    OVERLAP_WORDS,
    chunk_text,
    estimated_tokens,
)
from app.services.material_text import ExtractionFailed, extract_text
from embeddingsupport import blank_pdf, docx_with, encrypted_pdf, pdf_with_text

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "materials"


# --- Extraction ------------------------------------------------------------------


def test_pdf_text_is_extracted_page_by_page():
    text = extract_text(
        "loops.pdf",
        pdf_with_text("A loop repeats a block.", "range(a, b) excludes b."),
    )
    assert "A loop repeats a block." in text
    assert "range(a, b) excludes b." in text
    assert text.index("repeats") < text.index("excludes")


def test_docx_paragraphs_and_tables_are_extracted():
    text = extract_text(
        "unit.docx",
        docx_with(
            ["Recursion", "A base case stops the calls."],
            table=[["Problem", "Base case"], ["Sum of a list", "empty list"]],
        ),
    )
    assert "A base case stops the calls." in text
    assert "Sum of a list | empty list" in text


def test_markdown_and_text_keep_their_content():
    assert extract_text("a.md", "﻿# Title\r\n\r\n\r\n\r\nBody\n".encode()) == (
        "# Title\n\nBody"
    )
    assert extract_text("a.txt", b"plain   \ntext") == "plain\ntext"


@pytest.mark.parametrize(
    "name, content, code",
    [
        ("scan.pdf", blank_pdf(), "no_text"),
        ("locked.pdf", encrypted_pdf(), "encrypted_file"),
        ("broken.pdf", b"%PDF-1.4\nthis is not a pdf body", "unreadable_file"),
        ("broken.docx", b"PK\x03\x04not a package", "unreadable_file"),
        ("empty.docx", docx_with([]), "no_text"),
        ("spaces.md", b"   \n\n\t \n", "no_text"),
        ("latin1.txt", "café".encode("latin-1"), "unreadable_file"),
        ("unknown.xyz", b"text", "unreadable_file"),
    ],
    ids=[
        "scan",
        "encrypted",
        "broken-pdf",
        "broken-docx",
        "empty-docx",
        "blank-md",
        "bad-encoding",
        "unknown-type",
    ],
)
def test_unusable_files_fail_with_a_safe_code(name, content, code):
    with pytest.raises(ExtractionFailed) as failed:
        extract_text(name, content)
    assert failed.value.code == code


# --- Chunking --------------------------------------------------------------------


def words(n: int, prefix: str = "w") -> str:
    return " ".join(f"{prefix}{i}" for i in range(n))


def test_sizes_follow_the_approved_500_and_50_tokens():
    assert CHUNK_WORDS == 303 and OVERLAP_WORDS == 30
    assert estimated_tokens(words(CHUNK_WORDS)) <= 500


def test_short_text_is_one_chunk():
    assert chunk_text("One short paragraph.") == ["One short paragraph."]
    assert chunk_text("") == []


def test_paragraphs_are_kept_whole_and_chunks_overlap():
    paragraphs = [words(150, f"p{n}-") for n in range(6)]  # 900 words
    chunks = chunk_text("\n\n".join(paragraphs))
    assert len(chunks) >= 3
    for chunk in chunks:
        assert len(chunk.split()) <= CHUNK_WORDS
    for previous, following in zip(chunks, chunks[1:], strict=False):
        tail = previous.split()[-OVERLAP_WORDS:]
        assert following.split()[: len(tail)] == tail
    # Every word of the text is in some chunk.
    covered = set(" ".join(chunks).split())
    assert covered == set(" ".join(paragraphs).split())


def test_long_paragraphs_split_at_sentences_then_words():
    sentence = "This sentence has exactly eight words in it. "
    paragraph = sentence * 100  # 800 words, one paragraph
    chunks = chunk_text(paragraph)
    assert all(len(c.split()) <= CHUNK_WORDS for c in chunks)
    assert all(c.rstrip().endswith(".") for c in chunks)

    giant = words(1000)  # one "sentence" longer than a chunk
    pieces = chunk_text(giant)
    assert all(len(p.split()) <= CHUNK_WORDS for p in pieces)
    assert set(" ".join(pieces).split()) == set(giant.split())


def test_chunking_is_deterministic():
    text = (FIXTURES / "10-algorithms-efficiency.md").read_text(encoding="utf-8")
    assert chunk_text(text) == chunk_text(text)


def test_every_pilot_material_gives_chunks_within_size():
    for path in sorted(FIXTURES.glob("*.md")):
        if path.name == "README.md":
            continue
        chunks = chunk_text(extract_text(path.name, path.read_bytes()))
        assert len(chunks) >= 2, path.name
        assert all(estimated_tokens(c) <= 500 for c in chunks), path.name


def test_overlap_must_be_smaller_than_the_chunk():
    with pytest.raises(ValueError):
        chunk_text("text", chunk_words=10, overlap_words=10)
