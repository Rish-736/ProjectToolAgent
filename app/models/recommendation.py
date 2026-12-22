"""The judgement about each candidate, with the points and the reasons behind it."""

from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.discovery import Candidate, Kind, Need


class Verdict(StrEnum):
    ESSENTIAL = "ESSENTIAL"
    RECOMMENDED = "RECOMMENDED"
    OPTIONAL = "OPTIONAL"
    WAITING = "WAITING FOR YOU"  # the documents disagree, so there is nothing to judge yet
    REJECTED = "REJECTED"


class Assistant(StrEnum):
    CLAUDE = "Claude Code"
    CODEX = "Codex"


ASSISTANT_KINDS = (Kind.MCP, Kind.PLUGIN, Kind.CLAUDE_SKILL, Kind.CODEX_SKILL)


class Points(BaseModel):
    criterion: str
    points: int
    maximum: int
    reason: str


class Recommendation(BaseModel):
    candidate: Candidate
    needs: list[Need]
    verdict: Verdict
    planned: bool
    """The documents already chose it. The app only checks it and does not suggest it."""
    installed: bool = False
    why: str
    points: list[Points]
    attention: list[str] = Field(default_factory=list)
    """Things the user should look at, even if the verdict is positive."""
    assistants: list[Assistant] = Field(default_factory=list)
    """For AI integrations: the assistants this one was chosen for."""

    @property
    def score(self) -> int:
        return sum(p.points for p in self.points)

    @property
    def for_assistant(self) -> bool:
        return self.candidate.kind in ASSISTANT_KINDS


class Evaluation(BaseModel):
    assistants: list[Assistant]
    items: list[Recommendation]
    notes: list[str] = Field(default_factory=list)
    """Remarks about the plan as a whole, such as two tools for the same job."""

    def pick(self, *verdicts: str, planned: bool | None = None, assistant: bool | None = None) -> list[Recommendation]:
        return [
            r for r in self.items
            if r.verdict in verdicts
            and (planned is None or r.planned == planned)
            and (assistant is None or r.for_assistant == assistant)
        ]
