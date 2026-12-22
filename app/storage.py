"""Keeps each analyzed project in its own folder inside output/."""

import hashlib
import json
import logging
import os
import re
import secrets
import shutil
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app import config
from app.analysis.conflict_detector import apply_answers
from app.analysis.project_analyzer import analyze
from app.ai.reviewer import add_review
from app.models.discovery import Discovery
from app.models.document import ParsedDocument
from app.models.project import ProjectAnalysis
from app.models.recommendation import Assistant
from app.models.review import AiReview
from app.models.setup import System
from app.models.testing import Run, TestingState

log = logging.getLogger(__name__)
_documents = TypeAdapter(list[ParsedDocument])
# Only set on the public website, where each request works in its own temporary folder.
request_root: ContextVar[Path | None] = ContextVar("request_root", default=None)


def new_id() -> str:
    return secrets.token_hex(8)


def folder(project_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{16}", project_id):
        raise FileNotFoundError(project_id)
    return (request_root.get() or config.OUTPUT_DIR) / project_id


def save(project_id: str, documents: list[ParsedDocument], new_images: Path | None = None) -> None:
    """Analyze and store the documents. new_images replaces the stored diagram pages."""
    analysis = analyze(documents, project_id)
    target = folder(project_id)
    target.mkdir(parents=True, exist_ok=True)
    if new_images is not None:
        shutil.rmtree(target / "pages", ignore_errors=True)
        if new_images.exists():
            shutil.copytree(new_images, target / "pages")
    (target / "documents.json").write_bytes(_documents.dump_json(documents, indent=1))
    (target / "analysis.json").write_text(analysis.model_dump_json(indent=1), encoding="utf-8")


    # Both were made from the earlier documents.
    (target / "ai_review.json").unlink(missing_ok=True)
    (target / "discovery.json").unlink(missing_ok=True)
    _forget_ai_answers(project_id)


class ProjectEntry(BaseModel):
    """One line of the project list."""

    id: str
    name: str
    analyzed: datetime
    documents: list[str]
    next_page: str
    next_step: str


def list_projects() -> list[ProjectEntry]:
    """Newest first. A damaged project is skipped, so it cannot block the start page."""
    if config.HOSTED:
        return []  # projects belong to different people, so only the browser remembers its own
    entries = []
    for base in config.OUTPUT_DIR.glob("*") if config.OUTPUT_DIR.is_dir() else []:
        if not re.fullmatch(r"[0-9a-f]{16}", base.name) or not (base / "analysis.json").is_file():
            continue
        try:
            analysis = load_rules_only(base.name)
        except (ValidationError, OSError):
            log.warning("The project in %s could not be read", base)
            continue
        page, step = "", "Review"
        if (base / "testing.json").exists():
            page, step = "/testing", "Testing"
        elif (base / "discovery.json").exists():
            page, step = "/setup", "Setup"
        entries.append(
            ProjectEntry(id=base.name, name=analysis.name, analyzed=analysis.created, documents=[d.filename for d in analysis.documents], next_page=page, next_step=step)
        )
    return sorted(entries, key=lambda e: e.analyzed, reverse=True)


def delete_project(project_id: str) -> None:
    """Remove everything this app stored about the project. The user's own files are not touched."""
    shutil.rmtree(folder(project_id))


def load_documents(project_id: str) -> list[ParsedDocument]:
    return _documents.validate_json((folder(project_id) / "documents.json").read_bytes())


def pages_folder(project_id: str) -> Path:
    return folder(project_id) / "pages"


def _load_answers(project_id: str) -> dict[str, str]:
    path = folder(project_id) / "answers.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save_answers(project_id: str, answers: dict[str, str]) -> None:
    path = folder(project_id) / "answers.json"
    path.write_text(json.dumps(answers, indent=1, ensure_ascii=False), encoding="utf-8")


def _forget_ai_answers(project_id: str) -> None:
    """AI questions are numbered, so an old answer must not end up at a new question."""
    answers = _load_answers(project_id)
    kept = {key: value for key, value in answers.items() if not key.startswith("ai:")}
    if kept != answers:
        _save_answers(project_id, kept)


def load_rules_only(project_id: str) -> ProjectAnalysis:
    """The analysis without AI findings and answers. Raise FileNotFoundError if there is no such project."""
    return ProjectAnalysis.model_validate_json((folder(project_id) / "analysis.json").read_text(encoding="utf-8"))


def load(project_id: str) -> ProjectAnalysis:
    """The complete analysis. Raise FileNotFoundError if there is no such project."""
    analysis = load_rules_only(project_id)
    path = folder(project_id) / "ai_review.json"
    if path.exists():
        analysis = add_review(analysis, AiReview.model_validate_json(path.read_text(encoding="utf-8")))
    return apply_answers(analysis, _load_answers(project_id))


def save_review(project_id: str, review: AiReview) -> None:
    _forget_ai_answers(project_id)
    (folder(project_id) / "ai_review.json").write_text(review.model_dump_json(indent=1), encoding="utf-8")


def delete_review(project_id: str) -> None:
    _forget_ai_answers(project_id)
    (folder(project_id) / "ai_review.json").unlink(missing_ok=True)


def save_discovery(project_id: str, discovery: Discovery) -> None:
    (folder(project_id) / "discovery.json").write_text(discovery.model_dump_json(indent=1), encoding="utf-8")


def load_discovery(project_id: str) -> tuple[Discovery | None, bool]:
    """The last search, and whether the analysis has changed since then."""
    base = folder(project_id)
    path = base / "discovery.json"
    if not path.exists():
        return None, False
    changed = max((p.stat().st_mtime for p in (base / "answers.json", base / "ai_review.json") if p.exists()), default=0)
    try:
        discovery = Discovery.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError:
        return None, False  # saved by an older version of this app, so search again
    return discovery, changed > path.stat().st_mtime


class SetupChoices(BaseModel):
    system: System = System.WINDOWS if os.name == "nt" else System.UNIX
    tools: dict[str, bool] = Field(default_factory=dict)
    """Only where the user decided. Everything else follows the verdict."""


def save_setup_choices(project_id: str, choices: SetupChoices) -> None:
    (folder(project_id) / "setup.json").write_text(choices.model_dump_json(indent=1), encoding="utf-8")


def load_setup_choices(project_id: str) -> SetupChoices:
    path = folder(project_id) / "setup.json"
    return SetupChoices.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else SetupChoices()


def load_testing(project_id: str) -> TestingState:
    path = folder(project_id) / "testing.json"
    return TestingState.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else TestingState()


def save_testing(project_id: str, state: TestingState) -> None:
    (folder(project_id) / "testing.json").write_text(state.model_dump_json(indent=1), encoding="utf-8")


def save_run(project_id: str, run: Run) -> None:
    """Only the latest run of each command is kept."""
    runs = folder(project_id) / "runs"
    runs.mkdir(exist_ok=True)
    name = hashlib.sha256(run.suite.key.encode()).hexdigest()[:16]
    (runs / f"{name}.json").write_text(run.model_dump_json(indent=1), encoding="utf-8")


def load_runs(project_id: str) -> list[Run]:
    files = sorted((folder(project_id) / "runs").glob("*.json"))
    return sorted((Run.model_validate_json(f.read_text(encoding="utf-8")) for f in files), key=lambda r: r.suite.key)


def delete_runs(project_id: str) -> None:
    shutil.rmtree(folder(project_id) / "runs", ignore_errors=True)


def save_assistants(project_id: str, assistants: list[Assistant]) -> None:
    (folder(project_id) / "assistants.json").write_text(json.dumps(assistants), encoding="utf-8")


def load_assistants(project_id: str) -> list[Assistant]:
    """Both, until the user says otherwise."""
    path = folder(project_id) / "assistants.json"
    return [Assistant(a) for a in json.loads(path.read_text(encoding="utf-8"))] if path.exists() else list(Assistant)


def save_answer(project_id: str, key: str, answer: str | None) -> None:
    """An answer of None reopens the question."""
    answers = _load_answers(project_id)
    if answer is None:
        answers.pop(key, None)
    else:
        answers[key] = answer
    _save_answers(project_id, answers)
