"""Reads the result files of test tools.

Results come from files or formats made for programs, not from guessing in normal output. When a
result cannot be read, the answer is an empty list, and an empty list never counts as passed.
"""

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from app.models.testing import Outcome, Result

_COLORS = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_MAX_TEXT = 6000


def plain(text: str) -> str:
    return _COLORS.sub("", text).replace("\r\n", "\n")


def _cut(text: object) -> str:
    return plain(str(text or "")).strip()[:_MAX_TEXT]


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")[:400]


def _number(value: object) -> float:
    try:
        return round(float(str(value)), 3)
    except ValueError:
        return 0


def read_junit(path: Path) -> list[Result]:
    """pytest and the Node.js test runner."""
    results = []
    for case in ET.parse(path).getroot().iter("testcase"):
        bad = case.find("failure") if case.find("failure") is not None else case.find("error")
        outcome, message, details = Outcome.PASSED, "", ""
        if bad is not None:
            outcome = Outcome.FAILED
            details = _cut(bad.text or bad.get("message"))
            message = _cut(bad.get("message")) or _first_line(details)
        elif case.find("skipped") is not None:
            outcome, message = Outcome.SKIPPED, _cut(case.find("skipped").get("message"))  # type: ignore[union-attr]
        group = case.get("classname") or ""
        name = case.get("name") or ""
        full = f"{group}.{name}" if group and group != "test" else name
        results.append(Result(name=full, file=case.get("file") or "", outcome=outcome, seconds=_number(case.get("time")), message=message[:400], details=details))
    return results


def read_jest(path: Path) -> list[Result]:
    """Jest and Vitest use the same format."""
    data = json.loads(path.read_text(encoding="utf-8"))
    results = []
    states = {"passed": Outcome.PASSED, "failed": Outcome.FAILED}
    for file in data.get("testResults") or []:
        cases = file.get("assertionResults") or []
        for case in cases:
            details = _cut("\n".join(case.get("failureMessages") or []))
            results.append(
                Result(
                    name=str(case.get("fullName") or case.get("title") or "").strip(), file=str(file.get("name") or ""),
                    outcome=states.get(str(case.get("status")), Outcome.SKIPPED), seconds=_number((case.get("duration") or 0) / 1000),
                    message=_first_line(details), details=details,
                )
            )
        if not cases and file.get("status") == "failed":
            details = _cut(file.get("message"))
            results.append(Result(name="(the file could not be loaded)", file=str(file.get("name") or ""), outcome=Outcome.FAILED, message=_first_line(details), details=details))
    return results


def read_playwright(path: Path) -> list[Result]:
    data = json.loads(path.read_text(encoding="utf-8"))
    results: list[Result] = []

    def walk(suite: dict[str, Any], above: list[str]) -> None:
        title = str(suite.get("title") or "")
        names = above if title == suite.get("file") else [*above, title]
        for spec in suite.get("specs") or []:
            for test in spec.get("tests") or []:
                status = str(test.get("status"))
                attempts = test.get("results") or []
                error = next((a.get("error") for a in reversed(attempts) if a.get("error")), None) or {}
                details = _cut(error.get("stack") or error.get("message"))
                project = str(test.get("projectName") or "")
                name = " ".join(filter(None, [*names, str(spec.get("title") or ""), f"[{project}]" if project else ""]))
                # "flaky" means that it failed first and passed when it was repeated.
                outcome = {"expected": Outcome.PASSED, "skipped": Outcome.SKIPPED}.get(status, Outcome.FAILED)
                message = "It failed at first and passed when it was repeated." if status == "flaky" else _first_line(details)
                results.append(Result(name=name, file=str(spec.get("file") or ""), outcome=outcome, seconds=_number(sum(a.get("duration") or 0 for a in attempts) / 1000), message=message, details=details))
        for inner in suite.get("suites") or []:
            walk(inner, names)

    for suite in data.get("suites") or []:
        walk(suite, [])
    for error in data.get("errors") or []:
        details = _cut(error.get("stack") or error.get("message"))
        results.append(Result(name="(the tests could not be started)", outcome=Outcome.FAILED, message=_first_line(details), details=details))
    return results


def read_unittest(output: str) -> list[Result]:
    """unittest has no result file. Its text is compared with its own totals, because a test can print anything."""
    results = []
    blocks = dict(re.findall(r"^(?:FAIL|ERROR): (\S+ \([^)]*\))[^\n]*\n(?:[^\n]*\n)?-+\n(.*?)(?=\n={20,}|\n-{20,}\nRan )", output, re.S | re.M))
    body = output.split("\n" + "=" * 70)[0].split("\n" + "-" * 70)[0]
    starts = list(re.finditer(r"^(\S+) (\([\w.<>]+\))(?:\n[^\n]*?)?(?= \.\.\. )", body, re.M))
    for start, following in zip(starts, [*starts[1:], None], strict=True):
        part = body[start.end() : following.start() if following else len(body)]
        words = re.findall(r"(?:^| )(ok|FAIL|ERROR|skipped .*|expected failure|unexpected success)$", part, re.M)
        if not words:
            return []
        name, place = start.groups()
        outcome = Outcome.PASSED if words[-1] in ("ok", "expected failure") else Outcome.SKIPPED if words[-1].startswith("skipped") else Outcome.FAILED
        details = _cut(blocks.get(f"{name} {place}"))
        inside = place.strip("()")
        results.append(
            Result(
                name=inside if inside.endswith(name) else f"{inside}.{name}", outcome=outcome,
                message=details.splitlines()[-1][:400] if details else "", details=details,
            )
        )
    total = re.search(r"^Ran (\d+) tests?", output, re.M)
    ending = re.findall(r"^(OK|FAILED)(?: \(([^)]*)\))?$", output, re.M)
    if not total or not ending:
        return []
    numbers = {k: int(v) for k, v in re.findall(r"([a-z ]+)=(\d+)", ending[-1][1])}
    failed = sum(v for k, v in numbers.items() if k.strip() in ("failures", "errors", "unexpected successes"))
    found = sum(r.outcome == Outcome.FAILED for r in results)
    return results if len(results) == int(total.group(1)) and found == failed else []


def read_go(output: str) -> list[Result]:
    texts: dict[tuple[str, str], list[str]] = {}
    results = []
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        key = (str(event.get("Package") or ""), str(event.get("Test") or ""))
        action = event.get("Action")
        if action in ("output", "build-output"):
            texts.setdefault(key, []).append(str(event.get("Output") or ""))
        elif action in ("pass", "fail", "skip"):
            details = _cut("".join(texts.get(key, []))) if action == "fail" else ""
            if key[1]:
                outcome = {"pass": Outcome.PASSED, "fail": Outcome.FAILED, "skip": Outcome.SKIPPED}[action]
                results.append(Result(name=key[1], file=key[0], outcome=outcome, seconds=_number(event.get("Elapsed")), message=_first_line(details), details=details))
            elif action == "fail" and not any(r.file == key[0] and r.outcome == Outcome.FAILED for r in results):
                results.append(Result(name="(the package could not be tested)", file=key[0], outcome=Outcome.FAILED, message=_first_line(details), details=details))
    return results


def read_cargo(output: str) -> list[Result]:
    blocks = dict(re.findall(r"^---- (\S+) stdout ----\n(.*?)(?=\n---- |\n\nfailures:|\Z)", output, re.S | re.M))
    states = {"ok": Outcome.PASSED, "FAILED": Outcome.FAILED, "ignored": Outcome.SKIPPED}
    return [
        Result(name=name, outcome=states[word], message=_first_line(_cut(blocks.get(name))), details=_cut(blocks.get(name)))
        for name, word in re.findall(r"^test (\S.*?) \.\.\. (ok|FAILED|ignored)", output, re.M)
    ]


def read_results(tool: str, file: Path, output: str) -> list[Result]:
    """Raise ValueError, KeyError or ET.ParseError when the result is damaged."""
    if tool in ("pytest", "Node.js test runner"):
        return read_junit(file) if file.is_file() else []
    if tool in ("Vitest", "Jest"):
        return read_jest(file) if file.is_file() else []
    if tool == "Playwright":
        return read_playwright(file) if file.is_file() else []
    reader = {"unittest": read_unittest, "Go tests": read_go, "Rust tests": read_cargo}[tool]
    return reader(output)
