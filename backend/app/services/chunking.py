"""Split material text into overlapping chunks (issue #28).

P0-07 S6 (approved 3 Nov 2026): chunks of about 500 tokens with 50 tokens of
overlap. The embedding model's tokenizer is not published, so tokens are
estimated from words (user decision, 9 Dec 2026). The ratio was measured with
the approved model itself on 9 Dec 2026: the twelve pilot materials (8,367
words in 27 chunks, Markdown with Python examples) counted 13,840 prompt
tokens, about 1.65 tokens per word. So a chunk holds up to 303 words, and the
next chunk repeats the last 30 words.

Chunks follow the text's structure where possible: paragraphs (blank-line
separated) stay together, a long paragraph is split at sentence ends, and only
a single sentence longer than a chunk is cut between words. The same text
always gives the same chunks.
"""

import re

TOKENS_PER_WORD = 1.65
CHUNK_TOKENS = 500
OVERLAP_TOKENS = 50
CHUNK_WORDS = int(CHUNK_TOKENS / TOKENS_PER_WORD)  # 303
OVERLAP_WORDS = int(OVERLAP_TOKENS / TOKENS_PER_WORD)  # 30

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[`#*-])")


def estimated_tokens(text: str) -> int:
    return round(len(text.split()) * TOKENS_PER_WORD)


def chunk_text(
    text: str, *, chunk_words: int = CHUNK_WORDS, overlap_words: int = OVERLAP_WORDS
) -> list[str]:
    if not 0 <= overlap_words < chunk_words:
        raise ValueError("overlap must be smaller than the chunk size")
    units = _units(text, chunk_words)
    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for unit in units:
        words = len(unit.split())
        if current and size + words > chunk_words:
            chunks.append("\n\n".join(current))
            current = _overlap(current, overlap_words)
            size = sum(len(part.split()) for part in current)
            if size + words > chunk_words:  # the overlap alone leaves no room
                current, size = [], 0
        current.append(unit)
        size += words
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def _units(text: str, chunk_words: int) -> list[str]:
    """Paragraphs, split into sentences or word runs when too long."""
    units: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph.split()) <= chunk_words:
            units.append(paragraph)
            continue
        for sentence in _SENTENCE_END.split(paragraph):
            words = sentence.split()
            if len(words) <= chunk_words:
                units.append(sentence.strip())
            else:
                units.extend(
                    " ".join(words[i : i + chunk_words])
                    for i in range(0, len(words), chunk_words)
                )
    return units


def _overlap(parts: list[str], overlap_words: int) -> list[str]:
    """The end of the previous chunk, about ``overlap_words`` words long."""
    if overlap_words == 0:
        return []
    words = " ".join(parts).split()
    return [" ".join(words[-overlap_words:])]
