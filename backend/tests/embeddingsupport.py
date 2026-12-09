"""Test doubles for material processing (issue #28): real files built in memory
and an ``EmbeddingClient`` over the scripted #18 transport."""

import io

from app.llm.embeddings import APPROVED_EMBEDDING_SPACE, EmbeddingClient
from app.llm.policy import DEFAULT_ROUTES_FILE, load_registry
from app.llm.testing import FakeClock, ScriptedEmbeddingTransport


def embedding_client(steps=()) -> tuple[EmbeddingClient, ScriptedEmbeddingTransport]:
    """The real client (model and dimension checks) over a scripted transport.
    Steps are ``ProviderError`` instances or ``(model, dimension)`` replies; with
    no steps left, every call succeeds with the approved model."""
    clock = FakeClock()
    transport = ScriptedEmbeddingTransport(clock, steps)
    client = EmbeddingClient(
        transport,
        load_registry(DEFAULT_ROUTES_FILE).policy,
        configured_model=APPROVED_EMBEDDING_SPACE.model,
        clock=clock,
        sleep=clock.sleep,
    )
    return client, transport


def pdf_with_text(*pages: str) -> bytes:
    """A small, valid PDF whose pages carry real text (Helvetica)."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        None,  # pages, filled in below
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids = []
    for text in pages:
        lines = [
            line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            for line in text.split("\n")
        ]
        ops = ["BT /F1 11 Tf 14 TL 50 780 Td"]
        ops += [f"({line}) Tj T*" for line in lines]
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objects.append(
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)
        )
        content_ref = len(objects)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % content_ref
        )
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, xref)
    )
    return out.getvalue()


def blank_pdf() -> bytes:
    """A PDF page with no text layer, like a scan."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def encrypted_pdf() -> bytes:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_with_text("secret"))))
    writer.encrypt("pw")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def docx_with(paragraphs: list[str], table: list[list[str]] | None = None) -> bytes:
    from docx import Document

    document = Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    if table:
        grid = document.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                grid.cell(r, c).text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
