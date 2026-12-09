"""Upload checks for material files (issue #27; P0-07 S5, approved 3 Nov 2026).

Approved: PDF, DOCX, Markdown and TXT, at most 10 MB. The extension chooses the
type, and the content must match it, so a renamed file is refused:

- PDF starts with ``%PDF-``.
- DOCX is a ZIP package with ``[Content_Types].xml`` and ``word/document.xml``.
- Markdown and TXT are UTF-8 text without NUL bytes.

Text extraction itself belongs to #28.
"""

import hashlib
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

from app.services.material_storage import MAX_BYTES

TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
}


class RejectedFile(ValueError):
    """A file that cannot be accepted. ``code`` and ``message`` are safe to show."""

    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CheckedFile:
    file_name: str  # safe for a storage path and a download name
    content_type: str
    sha256: str
    size: int


def check_file(original_name: str | None, content: bytes) -> CheckedFile:
    name = safe_file_name(original_name or "")
    extension = _extension(name)
    if extension not in TYPES:
        raise RejectedFile(
            "unsupported_file_type",
            "Upload a PDF, DOCX, Markdown (.md) or text (.txt) file.",
        )
    if not content:
        raise RejectedFile("empty_file", "The file is empty.")
    if len(content) > MAX_BYTES:
        raise RejectedFile("file_too_large", "The file is larger than 10 MB.")
    if not _content_matches(extension, content):
        raise RejectedFile(
            "file_content_mismatch",
            "The file's content does not match its type. Check that it opens correctly.",
        )
    return CheckedFile(
        file_name=name,
        content_type=TYPES[extension],
        sha256=hashlib.sha256(content).hexdigest(),
        size=len(content),
    )


def safe_file_name(original: str) -> str:
    """The last path segment, as ASCII letters, digits, ``.``, ``-`` and ``_``."""
    base = re.split(r"[\\/]", original)[-1]
    ascii_name = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", ascii_name).strip("._")
    if not cleaned:
        cleaned = "material"
    stem, dot, extension = cleaned.rpartition(".")
    if dot and stem:
        return f"{stem[:100]}.{extension[:10].lower()}"
    return cleaned[:100]


def default_title(file_name: str) -> str:
    stem, dot, _ = file_name.rpartition(".")
    if not dot:
        stem = file_name
    return re.sub(r"[_-]+", " ", stem).strip()[:200] or "Material"


def _extension(name: str) -> str:
    _, dot, extension = name.rpartition(".")
    return f".{extension.lower()}" if dot else ""


def _content_matches(extension: str, content: bytes) -> bool:
    if extension == ".pdf":
        return content.startswith(b"%PDF-")
    if extension == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as package:
                names = set(package.namelist())
        except (zipfile.BadZipFile, ValueError):
            return False
        return {"[Content_Types].xml", "word/document.xml"} <= names
    if b"\x00" in content:
        return False
    try:
        content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return True
