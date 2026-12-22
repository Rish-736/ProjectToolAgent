from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.analysis.project_analyzer import analyze
from app.ingestion.document_processor import process_document
from app.models.document import DocKind, ParsedDocument
from app.models.project import ProjectAnalysis
from samples.make_sample_pdf import build

SAMPLES = Path(__file__).parent.parent / "samples"


def md(text: str, kind: DocKind = DocKind.CONTEXT) -> ParsedDocument:
    return process_document(text.encode(), "doc.md", kind, Path("unused"))


def run(**documents: str) -> ProjectAnalysis:
    """Analyze Markdown given as architecture=, testing= or context=."""
    parsed = []
    for name, text in documents.items():
        document = md(text)
        document.kind = DocKind(name)
        parsed.append(document)
    return analyze(parsed, "0" * 16)


@pytest.fixture(scope="session")
def sample_pdf() -> bytes:
    return build()


@pytest.fixture(scope="session")
def sample_files(sample_pdf: bytes) -> dict[str, tuple[str, bytes]]:
    return {
        "architecture": ("sample_architecture.pdf", sample_pdf),
        "testing": ("sample_testing.md", (SAMPLES / "sample_testing.md").read_bytes()),
        "context": ("sample_context.md", (SAMPLES / "sample_context.md").read_bytes()),
    }


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from app.main import app

    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path / "output")
    return TestClient(app, base_url="http://127.0.0.1")
