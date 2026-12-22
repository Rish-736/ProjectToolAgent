"""Compares the runtime a package needs with the version the project uses.

Documents rarely give a full version. "Node.js 20" stands for every 20.x, so the answer can also be
"only from 20.19".
"""

import re
from enum import StrEnum

from app.models.discovery import Candidate, PastVersion
from app.models.project import ProjectAnalysis

Version = tuple[int, int, int]
Range = tuple[Version, Version]  # from the first version up to, but not including, the second
_ANY: Version = (0, 0, 0)
_END: Version = (10**6, 0, 0)
_TOKEN = re.compile(r"(\^|~=|~|>=|<=|==|!=|>|<|=|)v?(\d+|[x*])(?:\.(\d+|[x*]))?(?:\.(\d+|[x*]))?[\w.+-]*")


class Fit(StrEnum):
    YES = "yes"
    PARTLY = "partly"
    OLDER = "only an older version"
    NO = "no"
    UNKNOWN = "unknown"


def _bump(parts: list[int]) -> Version:
    """The first version after everything that starts with these numbers."""
    raised = [*parts[:-1], parts[-1] + 1]
    return tuple([*raised, 0, 0][:3])  # type: ignore[return-value]


def _token(text: str) -> Range | None:
    match = _TOKEN.fullmatch(text)
    if not match:
        return None
    sign, *raw = match.groups()
    parts: list[int] = []
    for number in raw:
        if number is None or not number.isdigit():
            break
        parts.append(int(number))
    if not parts or sign == "!=":
        return _ANY, _END  # leaving out single versions does not change the answer in practice
    start: Version = tuple([*parts, 0, 0][:3])  # type: ignore[assignment]
    if sign == "^":
        return start, _bump(parts[:1])
    if sign == "~":
        return start, _bump(parts[:2])
    if sign == "~=":
        return start, _bump(parts[:-1] or parts)
    if sign == ">=":
        return start, _END
    if sign == ">":
        return _bump(parts), _END
    if sign == "<":
        return _ANY, start
    if sign == "<=":
        return _ANY, _bump(parts)
    return start, _bump(parts)


def parse_ranges(text: str) -> list[Range] | None:
    """Understand the notations of npm and Python. None when the text cannot be understood."""
    ranges = []
    for option in text.split("||"):
        option = re.sub(r"(\S+)\s+-\s+(\S+)", r">=\1 <=\2", option.strip())
        option = re.sub(r"(>=|<=|~=|==|!=|[\^~<>=])\s+", r"\1", option)
        low, high = _ANY, _END
        for part in re.split(r"[,\s]+", option):
            if not part:
                continue
            limits = _token(part)
            if limits is None:
                return None
            low, high = max(low, limits[0]), min(high, limits[1])
        if low < high:
            ranges.append((low, high))
    return ranges


def _short(version: Version) -> str:
    return re.sub(r"(?:\.0)+$", "", ".".join(map(str, version)))


def compare(needed: str, version: str) -> tuple[Fit, str]:
    """Also return the lowest fitting version when only some versions fit."""
    allowed, project = parse_ranges(needed), _token(version)
    if allowed is None or project is None:
        return Fit.UNKNOWN, ""
    shared = [(max(a, project[0]), min(b, project[1])) for a, b in allowed]
    shared = [r for r in shared if r[0] < r[1]]
    if not shared:
        return Fit.NO, ""
    if any(low == project[0] and high == project[1] for low, high in shared):
        return Fit.YES, ""
    return Fit.PARTLY, _short(min(shared)[0])


def suitable_version(candidate: Candidate, analysis: ProjectAnalysis) -> str:
    """The newest version that runs on the project's runtime. Empty when none is known."""
    for option in [PastVersion(version=candidate.version, runs_on=candidate.runs_on), *candidate.past_versions]:
        runtime, _, needed = option.runs_on.partition(" ")
        technology = next((t for t in analysis.technologies if t.name == runtime and not t.ruled_out), None)
        if not needed or not technology or not technology.version:
            return option.version
        if compare(needed, technology.version)[0] in (Fit.YES, Fit.PARTLY):
            return option.version
    return ""


def check_runtime(candidate: Candidate, analysis: ProjectAnalysis) -> tuple[Fit, str]:
    """The message is empty when there is nothing to tell the user."""
    match = re.fullmatch(r"(Python|Node\.js) (.+)", candidate.runs_on)
    if not match:
        return Fit.YES, ""  # it names no runtime
    runtime, needed = match.groups()
    technology = next((t for t in analysis.technologies if t.name == runtime and not t.ruled_out), None)
    if any(c.subject == "version" and c.target == runtime for c in analysis.open_conflicts):
        return Fit.UNKNOWN, f"It needs {runtime} {needed}. Your documents disagree about the version, so this could not be compared."
    if technology is None or not technology.version:
        return Fit.UNKNOWN, f"It needs {runtime} {needed}. Your documents do not give a version of {runtime}."
    fit, lowest = compare(needed, technology.version)
    if fit == Fit.NO:
        problem = f"Its newest version ({candidate.version}) needs {runtime} {needed}, but the project uses {technology.version}."
        older = suitable_version(candidate, analysis)
        if older:
            return Fit.OLDER, f"{problem} Version {older} suits."
        return fit, f"{problem} Use another version of {runtime}."
    if fit == Fit.PARTLY:
        return fit, f"It needs {runtime} {lowest} or newer. “{technology.version}” alone is not exact enough."
    if fit == Fit.UNKNOWN:
        return fit, f"It needs {runtime} {needed}. This could not be compared automatically."
    return fit, ""


def _describe(limits: Range) -> str:
    low, high = limits
    if high == _END:
        return f"{_short(low)} and newer"
    if high == (low[0] + 1, 0, 0):
        return f"{low[0]}.x" if low[1:] == (0, 0) else f"{low[0]}.x from {_short(low)}"
    return f"{_short(low)} up to, but not including, {_short(high)}"


def runtime_notes(kept: list[Candidate], analysis: ProjectAnalysis) -> list[str]:
    """For each runtime whose version is open: one sentence with the versions that suit every kept package."""
    notes = []
    for runtime in ("Node.js", "Python"):
        needed = [c for c in kept if c.runs_on.startswith(f"{runtime} ")]
        if not needed or all(check_runtime(c, analysis)[0] != Fit.UNKNOWN for c in needed):
            continue
        shared: list[Range] = [(_ANY, _END)]
        for candidate in needed:
            allowed = parse_ranges(candidate.runs_on.removeprefix(f"{runtime} "))
            if allowed is not None:
                shared = [(max(a, c), min(b, d)) for a, b in shared for c, d in allowed if max(a, c) < min(b, d)]
        disputed = any(c.subject == "version" and c.target == runtime for c in analysis.open_conflicts)
        problem = f"Your documents {'disagree about the' if disputed else 'do not give a'} version of {runtime}."
        if shared:
            versions = " or ".join(_describe(r) for r in sorted(set(shared)))
            notes.append(f"{problem} The packages chosen here work together with {runtime} {versions}.")
        else:
            notes.append(f"{problem} No single version suits the newest versions of all packages chosen here.")
    return notes
