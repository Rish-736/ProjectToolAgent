"""Candidate tools and the evidence behind them. A candidate is not a recommendation."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.document import SourceRef


class Kind(StrEnum):
    PACKAGE = "package"
    SOFTWARE = "software or service"
    MCP = "MCP server"
    PLUGIN = "Claude Code plugin"
    CLAUDE_SKILL = "Claude Code skill"
    CODEX_SKILL = "Codex skill"


class Check(StrEnum):
    CONFIRMED = "confirmed"
    FAILED = "failed"
    UNKNOWN = "could not check"


class Evidence(BaseModel):
    claim: str
    url: str
    result: Check
    detail: str = ""


class Need(BaseModel):
    """Why something is being looked for. Every candidate points to at least one need."""

    id: str
    technologies: list[str]
    """Names in sources.json. Several names are alternatives, of which one is enough."""
    aspect: str
    """'self' for the technology, 'driver' for a package that connects to it, 'assistant' for AI integrations."""
    text: str
    reason: str
    sources: list[SourceRef] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    test_ids: list[str] = Field(default_factory=list)
    only_proposed: bool = False
    disputed: bool = False
    installed: bool = False
    planned: bool = False
    """The documents name this technology themselves."""
    requested: bool = False
    """The documents ask for this kind of help for the developers."""
    from_ai: bool = False
    unsure: str = ""
    """Why the need may not apply. A tool for it is optional at most."""


class Setting(BaseModel):
    """A value the user has to provide, such as an address or a private key."""

    name: str
    what: str = ""
    official: bool = False
    """The maker's own library reads this exact name."""
    secret: bool = True


class Connection(BaseModel):
    """How an AI assistant reaches an MCP server. Empty when that could not be worked out safely."""

    url: str = ""
    command: list[str] = Field(default_factory=list)
    headers: dict[str, Setting] = Field(default_factory=dict)
    """Header name to the value it needs. Only headers that the registry marks as required."""
    environment: list[Setting] = Field(default_factory=list)
    may_need_key: bool = False
    """The registry lists a key without marking it as required."""

    @property
    def usable(self) -> bool:
        return bool(self.url or self.command)

    @property
    def settings(self) -> list[Setting]:
        return [*self.headers.values(), *self.environment]


class PastVersion(BaseModel):
    version: str
    runs_on: str


class Candidate(BaseModel):
    name: str
    technology: str = ""
    """The name in sources.json that led to this candidate."""
    kind: Kind
    identifier: str = ""
    """The exact package, server or skill name in its registry."""
    registry: str = ""
    summary: str = ""
    """The publisher's own words."""
    need_ids: list[str]
    version: str = ""
    updated: str = ""
    license: str = ""
    runs_on: str = ""
    docs_url: str = ""
    repo_url: str = ""
    claude_code: str = ""
    codex: str = ""
    sign_in: str = ""
    connection: Connection | None = None
    past_versions: list[PastVersion] = Field(default_factory=list)
    """For each runtime an older version asked for: the newest version that asks for it."""
    install_from: str = ""
    """For Claude Code skills: the plugin that contains the skill."""
    comes_with: int = 0
    """How many other skills that plugin brings along."""
    warnings: list[str] = Field(default_factory=list)
    evidence: list[Evidence]

    @property
    def verified(self) -> bool:
        return all(e.result == Check.CONFIRMED for e in self.evidence)


class LeftOut(BaseModel):
    name: str
    reason: str


class Discovery(BaseModel):
    created: datetime
    needs: list[Need]
    candidates: list[Candidate]
    left_out: list[LeftOut]

    def of_need(self, need_id: str) -> list[Candidate]:
        return [c for c in self.candidates if need_id in c.need_ids]
