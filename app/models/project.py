"""The structured result of analyzing a project's documents."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.document import DocKind, SourceRef, VisualPage


class Certainty(StrEnum):
    """How sure we are. Never upgraded: a guess stays a guess."""

    DOCUMENTED = "documented"  # a document says it plainly
    INFERRED = "inferred"  # worked out by the analyzer
    PROPOSED = "proposed"  # a document mentions it as an idea or an option
    ASSUMPTION = "assumption"  # a document calls it an assumption
    UNKNOWN = "unknown"  # a document says it is not known


class Requirement(BaseModel):
    id: str
    id_from_document: bool
    text: str
    kind: str  # functional, non-functional or constraint
    priority: str = ""
    certainty: Certainty
    sources: list[SourceRef]
    from_ai: bool = False


class Module(BaseModel):
    name: str
    description: str = ""
    mentions: list[str] = Field(default_factory=list)
    """Other modules named in the description. A hint about dependencies, not proof."""
    sources: list[SourceRef]
    from_ai: bool = False


class Technology(BaseModel):
    name: str
    category: str
    version: str = ""
    certainty: Certainty
    ruled_out: bool = False
    """A document says not to use it, or the user chose something else."""
    installed: bool = False
    """The context file says it is already installed."""
    recognized: bool = True
    """False when it is not in our catalogue and the name was copied from a technology table."""
    quote: str = ""
    sources: list[SourceRef]
    from_ai: bool = False


class TestNature(StrEnum):
    EXECUTABLE = "executable code"
    SPECIFICATION = "written description"
    MANUAL = "manual check"
    EXTERNAL = "needs hardware, a service or credentials"


class TestStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    NOT_IMPLEMENTED = "NOT IMPLEMENTED"
    NOT_RUN = "NOT RUN"
    MANUAL = "MANUAL VALIDATION REQUIRED"


class TestCase(BaseModel):
    id: str
    id_from_document: bool
    title: str
    category: str
    nature: TestNature
    status: TestStatus
    steps: str = ""
    expected: str = ""
    command: str = ""
    claimed_status: str = ""
    """What the document says about earlier results. Never treated as proof."""
    status_reason: str = ""
    """Why the status is what it is, once a project folder is connected."""
    requirement_ids: list[str] = Field(default_factory=list)
    unknown_requirement_ids: list[str] = Field(default_factory=list)
    """IDs this test refers to that no uploaded document defines."""
    link_certainty: Certainty | None = None
    modules: list[str] = Field(default_factory=list)
    source: SourceRef
    from_ai: bool = False


class Excerpt(BaseModel):
    text: str
    source: SourceRef
    from_ai: bool = False


class Topic(BaseModel):
    key: str
    title: str
    excerpts: list[Excerpt] = Field(default_factory=list)


class Gap(BaseModel):
    message: str
    advice: str
    critical: bool = False
    source: SourceRef | None = None
    from_ai: bool = False


class ConflictOption(BaseModel):
    label: str
    quote: str
    source: SourceRef


class Conflict(BaseModel):
    key: str
    """Stays the same when the same documents are analyzed again, so answers are kept."""
    topic: str
    question: str
    important: bool
    subject: str
    """'technology', 'use', 'version', 'requirement', 'test' or 'statement'."""
    target: str = ""
    """The technology name, requirement ID or test ID the conflict is about."""
    options: list[ConflictOption]
    answer: str | None = None
    from_ai: bool = False


class DocumentSummary(BaseModel):
    kind: DocKind
    filename: str
    title: str
    page_count: int | None
    requirements: int = 0
    modules: int = 0
    technologies: int = 0
    tests: int = 0
    warnings: list[str]
    visuals: list[VisualPage]


class ProjectAnalysis(BaseModel):
    id: str
    created: datetime
    name: str
    name_certainty: Certainty
    documents: list[DocumentSummary]
    topics: list[Topic]
    requirements: list[Requirement]
    modules: list[Module]
    technologies: list[Technology]
    tests: list[TestCase]
    conflicts: list[Conflict]
    gaps: list[Gap]
    ai_model: str = ""
    """The AI model whose findings are included. Empty when none was used."""
    ai_notes: list[str] = Field(default_factory=list)

    @property
    def open_conflicts(self) -> list[Conflict]:
        return [c for c in self.conflicts if c.answer is None]

    @property
    def disputed(self) -> set[str]:
        """IDs, names and texts that an unanswered disagreement is about."""
        return {name for c in self.open_conflicts for name in (c.target, *(o.label for o in c.options)) if name}

    @property
    def untested(self) -> list[Requirement]:
        covered = {rid for t in self.tests for rid in t.requirement_ids}
        return [r for r in self.requirements if r.id not in covered]
