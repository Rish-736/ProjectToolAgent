"""Checks an uploaded file and sends it to the right reader."""

import re
from pathlib import Path

from app import config
from app.ingestion.errors import DocumentError
from app.ingestion.md_reader import read_markdown
from app.ingestion.pdf_reader import read_pdf
from app.ingestion.redaction import redact_document
from app.models.document import DocKind, ParsedDocument


def max_bytes(kind: DocKind) -> int:
    return (config.MAX_PDF_MB if kind == DocKind.ARCHITECTURE else config.MAX_MD_MB) * 1024 * 1024


def process_document(data: bytes, filename: str, kind: DocKind, image_dir: Path) -> ParsedDocument:
    """Raise DocumentError, with a message for the user, if the file cannot be used."""
    name = re.sub(r"[\x00-\x1f]", "", re.split(r"[\\/]", filename)[-1])[:150] or "unnamed file"
    suffix = Path(name).suffix.lower()
    wants_pdf = kind == DocKind.ARCHITECTURE

    if not data:
        raise DocumentError("This file is empty. Check that you picked the right file.")
    if len(data) > max_bytes(kind):
        raise DocumentError(f"This file is larger than the {max_bytes(kind) // 1024**2} MB limit.")
    if wants_pdf and suffix != ".pdf":
        raise DocumentError("Upload a PDF here. Its name should end in .pdf.")
    if not wants_pdf and suffix not in (".md", ".markdown", ".txt"):
        raise DocumentError("Upload a Markdown file here. Its name should end in .md.")

    if wants_pdf:
        document = read_pdf(data, name, kind, image_dir)
    else:
        document = read_markdown(data, name, kind)
    if not document.blocks:
        raise DocumentError("No readable text was found in this file.")
    return redact_document(document)
