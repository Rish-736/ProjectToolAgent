"""What an AI model is asked for, and what is kept after checking it."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.project import Conflict, Excerpt, Gap, Module, Requirement, Technology, TestCase


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FoundRequirement(_Answer):
    piece: int
    quote: str
    text: str
    kind: Literal["functional", "non-functional", "constraint"]


class FoundModule(_Answer):
    piece: int
    quote: str
    name: str
    description: str


class FoundTechnology(_Answer):
    piece: int
    quote: str
    name: str
    category: str
    decision: Literal["chosen", "idea", "ruled_out"]


class FoundTest(_Answer):
    piece: int
    quote: str
    title: str
    expected: str


class Side(_Answer):
    piece: int
    quote: str
    statement: str


class FoundDisagreement(_Answer):
    topic: str
    question: str
    first: Side
    second: Side


class Question(_Answer):
    question: str
    why_it_matters: str


class DocumentAnswer(_Answer):
    requirements: list[FoundRequirement]
    modules: list[FoundModule]
    technologies: list[FoundTechnology]
    tests: list[FoundTest]
    disagreements: list[FoundDisagreement]
    questions: list[Question]


class PageDescription(_Answer):
    page: int
    description: str


class DiagramAnswer(_Answer):
    pages: list[PageDescription]


class AiReview(BaseModel):
    """Checked findings. They are added to the rule-based analysis and never replace it."""

    created: datetime
    provider: str
    model: str
    requirements: list[Requirement] = Field(default_factory=list)
    modules: list[Module] = Field(default_factory=list)
    technologies: list[Technology] = Field(default_factory=list)
    tests: list[TestCase] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list)
    diagrams: list[Excerpt] = Field(default_factory=list)
    discarded: int = 0
    """Items whose quote was not in the document."""
    notes: list[str] = Field(default_factory=list)
