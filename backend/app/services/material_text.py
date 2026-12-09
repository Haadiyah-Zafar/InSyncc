"""Text extraction from material files (issue #28).

User decision of 9 Dec 2026: ``pypdf`` for PDF and ``python-docx`` for DOCX;
Markdown and TXT are read as UTF-8 text. There is no OCR: a PDF without a text
layer (a scan) is refused as ``no_text``.

Failures raise :class:`ExtractionFailed` with a safe code, never file content:

- ``unreadable_file``: the file is damaged or not really of its type;
- ``encrypted_file``: a password-protected PDF;
- ``no_text``: nothing to index (empty, whitespace only, or scanned pages).
"""

import io
import logging
import re

logger = logging.getLogger("insync.materials")

PDF, DOCX, TEXT = "pdf", "docx", "text"


class ExtractionFailed(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def kind_of(file_name: str) -> str:
    extension = file_name.rpartition(".")[2].lower()
    if extension == "pdf":
        return PDF
    if extension == "docx":
        return DOCX
    if extension in ("md", "markdown", "txt"):
        return TEXT
    raise ExtractionFailed("unreadable_file")


def extract_text(file_name: str, content: bytes) -> str:
    """The file's text, with paragraphs separated by blank lines."""
    kind = kind_of(file_name)
    if kind == PDF:
        text = _pdf(content)
    elif kind == DOCX:
        text = _docx(content)
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ExtractionFailed("unreadable_file") from None
    text = _normalize(text)
    if not text.strip():
        raise ExtractionFailed("no_text")
    return text


def _pdf(content: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise ExtractionFailed("encrypted_file")
        pages = [page.extract_text() or "" for page in reader.pages]
    except ExtractionFailed:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as error:
        logger.info("pdf_unreadable error=%s", type(error).__name__)
        raise ExtractionFailed("unreadable_file") from None
    return "\n\n".join(pages)


def _docx(content: bytes) -> str:
    from docx import Document

    try:
        document = Document(io.BytesIO(content))
    except Exception as error:  # python-docx raises several unrelated types
        logger.info("docx_unreadable error=%s", type(error).__name__)
        raise ExtractionFailed("unreadable_file") from None
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            parts.append(" | ".join(cell for cell in cells if cell))
    return "\n\n".join(parts)


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
