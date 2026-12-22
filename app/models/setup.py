"""Setup instructions. The app writes them and never runs them."""

from enum import StrEnum

from pydantic import BaseModel, Field


class System(StrEnum):
    WINDOWS = "Windows"
    UNIX = "Mac or Linux"


class Where(StrEnum):
    TERMINAL = "Any terminal"
    PROJECT = "Terminal in your project folder"
    CLAUDE = "Inside Claude Code"
    CODEX = "Inside Codex"
    FILE = "A file in your project folder"
    BROWSER = "Your web browser"


class Step(BaseModel):
    title: str
    what: str
    why: str
    where: Where
    commands: list[str] = Field(default_factory=list)
    file_name: str = ""
    """When set, the user creates this file, and commands holds its content as a single entry."""
    links: list[str] = Field(default_factory=list)
    expect: str
    check: str = ""
    check_where: Where | None = None
    check_expect: str = ""
    if_it_fails: str
    skip_when: str = ""


class Section(BaseModel):
    key: str
    title: str
    intro: str
    steps: list[Step]


class PlannedSetting(BaseModel):
    name: str
    what: str
    used_by: str
    place: str
    """Where the value is kept."""


class SetupPlan(BaseModel):
    system: System
    sections: list[Section]
    files: dict[str, str] = Field(default_factory=dict)
    """Files the user can download, by name."""
    settings: list[PlannedSetting] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    """Open questions that would change these instructions."""
