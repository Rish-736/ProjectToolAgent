from pathlib import Path

import pymupdf
import pytest

from app import config
from app.ingestion.document_processor import process_document
from app.ingestion.errors import DocumentError
from app.ingestion.redaction import HIDDEN, redact
from app.models.document import BlockKind, DocKind
from tests.conftest import md

A, T = DocKind.ARCHITECTURE, DocKind.TESTING


def make_pdf(*pages: str) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 100), text, fontsize=11)
    return doc.tobytes()


# Markdown


def test_markdown_keeps_sections_lines_and_kinds():
    doc = md("# Top\n\nIntro **bold**\n\n## Sub\n\n- one\n- [ ] two\n\n```python\nx = 1\n```\n")
    kinds = [(b.kind, b.flat, b.line) for b in doc.blocks]
    assert kinds == [
        (BlockKind.HEADING, "Top", 1),
        (BlockKind.PARAGRAPH, "Intro bold", 3),
        (BlockKind.HEADING, "Sub", 5),
        (BlockKind.LIST_ITEM, "one", 7),
        (BlockKind.LIST_ITEM, "two", 8),
        (BlockKind.CODE, "x = 1", 10),
    ]
    assert doc.blocks[3].path == ["Top", "Sub"]
    assert doc.blocks[5].language == "python"


def test_markdown_table_keeps_column_names():
    row = md("| ID | Expected |\n|---|---|\n| T-1 | ok |\n").blocks[0]
    assert (row.kind, row.cells, row.line) == (BlockKind.TABLE_ROW, {"ID": "T-1", "Expected": "ok"}, 3)


def test_markdown_encodings():
    assert md("\ufeff# Héllo").title == "Héllo"
    assert process_document("# Héllo".encode("utf-16"), "a.md", T, Path()).title == "Héllo"
    legacy = process_document("# Héllo".encode("cp1252"), "a.md", T, Path())
    assert legacy.title == "Héllo" and "UTF-8" in legacy.warnings[0]


def test_markdown_pictures_are_reported():
    assert any("picture" in w for w in md("# A\n\n![flow](flow.png)").warnings)


@pytest.mark.parametrize(
    ("data", "name", "kind", "message"),
    [
        (b"", "a.md", T, "empty"),
        (b"  \n ", "a.md", T, "empty"),
        (b"PK\x03\x04\x00\x00", "a.md", T, "text file"),
        (b"# hi", "a.docx", T, ".md"),
        (b"# hi", "a.md", A, ".pdf"),
        (b"hello, not a pdf", "a.pdf", A, "not a PDF"),
        (b"%PDF-1.7 broken", "a.pdf", A, "damaged"),
        (b"x" * (config.MAX_MD_MB * 1024 * 1024 + 1), "a.md", T, "larger than"),
    ],
)
def test_bad_files_get_a_clear_message(tmp_path, data, name, kind, message):
    with pytest.raises(DocumentError, match=message):
        process_document(data, name, kind, tmp_path)


# PDF


def test_sample_pdf_structure(sample_pdf, tmp_path):
    doc = process_document(sample_pdf, "s.pdf", A, tmp_path)
    headings = [b.text for b in doc.blocks if b.kind == BlockKind.HEADING]
    assert headings[:4] == ["Greenhouse Guardian", "1. Overview", "2. Objectives", "3. System Architecture"]
    modules = next(b for b in doc.blocks if b.text.startswith("Sensor Node: Reads"))
    assert modules.path == ["Greenhouse Guardian", "3. System Architecture", "3.1 Modules"]
    assert modules.page == 1
    rows = [b for b in doc.blocks if b.kind == BlockKind.TABLE_ROW]
    assert [r.cells["ID"] for r in rows] == ["FR-01", "FR-02", "FR-03", "FR-04"]
    assert rows[0].path[-1] == "5. Functional Requirements"
    assert not any("ﬁ" in b.text or "ﬃ" in b.text for b in doc.blocks)


def test_diagram_page_is_reported_and_rendered_but_table_page_is_not(sample_pdf, tmp_path):
    doc = process_document(sample_pdf, "s.pdf", A, tmp_path)
    assert [v.page for v in doc.visuals] == [1]
    assert (tmp_path / "page-1.png").read_bytes().startswith(b"\x89PNG")
    assert any("not interpreted" in w for w in doc.warnings)


def test_password_protected_pdf(tmp_path):
    doc = pymupdf.open(stream=make_pdf("secret"), filetype="pdf")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    with pytest.raises(DocumentError, match="password"):
        process_document(data, "a.pdf", A, tmp_path)


def test_scanned_pdf_is_refused_and_blank_page_is_reported(tmp_path):
    with pytest.raises(DocumentError, match="scan"):
        process_document(make_pdf("", ""), "a.pdf", A, tmp_path)
    doc = process_document(make_pdf("Some words here", ""), "a.pdf", A, tmp_path)
    assert any("no readable text" in w and "2" in w for w in doc.warnings)


def test_too_many_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 1)
    with pytest.raises(DocumentError, match="2 pages"):
        process_document(make_pdf("one", "two"), "a.pdf", A, tmp_path)


def test_repeating_footer_is_removed(tmp_path):
    doc = pymupdf.open()
    for n in range(4):
        page = doc.new_page()
        page.insert_text((72, 200), f"Body text number {n} is unique", fontsize=11)
        page.insert_text((72, 820), f"Confidential, page {n + 1}", fontsize=8)
    text = " ".join(b.text for b in process_document(doc.tobytes(), "a.pdf", A, tmp_path).blocks)
    assert "Body text number 3" in text and "Confidential" not in text


# Secrets. The keys below are made up.


@pytest.mark.parametrize(
    "secret",
    [
        "sk-ant-" + "a1B2" * 8,
        "ghp_" + "a1B2" * 9,
        "AKIA" + "ABCD1234" * 2,
        "password: hunter2!x",
        "API_KEY=abc123def456",
        "postgres://admin:s3cretpw@db/app",
    ],
)
def test_secrets_are_hidden(secret):
    assert HIDDEN in redact(f"Use {secret} here")


@pytest.mark.parametrize(
    "text", ["Password: required", "The token must expire", "API key: <your-key>", "http://localhost:8000/x", "token: ${TOKEN1}"]
)
def test_normal_text_is_not_hidden(text):
    assert redact(text) == text


def test_secrets_in_tables_are_hidden_everywhere():
    doc = md("| Setting | Value |\n|---|---|\n| DB password | hunter2!x |\n")
    assert "hunter2" not in doc.model_dump_json()
    assert any("password or key" in w for w in doc.warnings)


def test_paragraph_after_a_list_is_separate(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    for y, x, text in [(100, 90, "• First item that is long and"), (113, 100, "continues here"), (126, 72, "A new paragraph")]:
        page.insert_htmlbox(pymupdf.Rect(x, y, 500, y + 16), f"<p style='margin:0;font-size:11pt'>{text}</p>")
    blocks = process_document(doc.tobytes(), "a.pdf", A, tmp_path).blocks
    assert [(b.kind, b.flat) for b in blocks] == [
        (BlockKind.LIST_ITEM, "First item that is long and continues here"),
        (BlockKind.PARAGRAPH, "A new paragraph"),
    ]
