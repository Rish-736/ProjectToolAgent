"""A connected project folder, the test commands found in it, and what happened when they ran."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.models.project import TestStatus


class Suite(BaseModel):
    """One command that runs tests. It is built by the app and never taken from a document."""

    key: str
    tool: str
    folder: str
    """Relative to the project folder. '.' for the folder itself."""
    command: list[str]
    shown: str
    """The command as the user sees and approves it."""
    test_files: int = 0
    problem: str = ""
    """Why it cannot run yet, and what to do."""
    warnings: list[str] = Field(default_factory=list)


class Part(BaseModel):
    """A folder with its own list of packages."""

    folder: str
    language: str
    packages: dict[str, str] = Field(default_factory=dict)
    """Package name to the version that the project asks for."""


class Inspection(BaseModel):
    folder: str
    files: int
    parts: list[Part]
    suites: list[Suite]
    notes: list[str] = Field(default_factory=list)


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


class Result(BaseModel):
    """One test that a test tool reported."""

    name: str
    file: str = ""
    outcome: Outcome
    seconds: float = 0
    message: str = ""
    details: str = ""


class RunState(StrEnum):
    WAITING = "waiting"
    RUNNING = "running"
    FINISHED = "finished"
    TIMED_OUT = "stopped after the time limit"
    STOPPED = "stopped by you"
    BROKEN = "no usable result"


class Run(BaseModel):
    suite: Suite
    state: RunState = RunState.WAITING
    started: datetime
    seconds: float = 0
    exit_code: int | None = None
    results: list[Result] = Field(default_factory=list)
    log: str = ""
    problem: str = ""
    fingerprint: str = ""
    """State of the project files when the run started. Shows whether a result is out of date."""

    def count(self, outcome: str) -> int:
        return sum(r.outcome == outcome for r in self.results)

    @property
    def clean(self) -> bool:
        return self.state == RunState.FINISHED and self.exit_code == 0 and bool(self.count("passed")) and not self.count("failed")


class ManualCheck(BaseModel):
    passed: bool
    note: str = ""
    when: datetime


class TestingState(BaseModel):
    """What the user decided. Runs are stored separately."""

    folder: str = ""
    trusted: bool = False
    links: dict[str, list[str]] = Field(default_factory=dict)
    """Documented test ID to results the user linked to it."""
    manual: dict[str, ManualCheck] = Field(default_factory=dict)


class Explanation(BaseModel):
    title: str
    meaning: str
    next_step: str
    place: str = ""
    """File and line inside the project."""


class Checked(BaseModel):
    """A documented test together with what really happened."""

    test_id: str
    status: TestStatus
    reason: str
    results: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    """Results that look related. They do not count until the user confirms them."""
