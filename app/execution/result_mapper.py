"""Connects real results with the tests in the documents.

A documented test counts as passed only if a result that clearly belongs to it passed. Clear means:
the test's name contains the documented ID, it has exactly the documented name, or the user said so.
Similar wording only leads to a suggestion.
"""

import re

from app.analysis.text import words
from app.models.project import ProjectAnalysis, TestCase, TestNature, TestStatus
from app.models.testing import Checked, Outcome, Run, RunState, TestingState


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def result_key(run: Run, index: int) -> str:
    result = run.results[index]
    return f"{run.suite.key}|{result.file}|{result.name}"


def _id_pattern(test_id: str) -> re.Pattern[str]:
    """TC-01 is found in test_tc_01_opens_valve, TC1 and "TC-001: opens the valve", but not in TC-011."""
    parts = re.findall(r"[A-Za-z]+|\d+", test_id)
    body = r"[-_. ]?".join(f"0*{int(p)}" if p.isdigit() else p for p in parts)
    return re.compile(rf"(?<![A-Za-z0-9]){body}(?![0-9]|\.\d)", re.I)


def _short_name(name: str) -> str:
    return re.split(r"[.:]", name.split("[")[0])[-1].strip().lower()


def check_tests(analysis: ProjectAnalysis, runs: list[Run], state: TestingState, now: str) -> dict[str, Checked]:
    """now is the current fingerprint of the project files."""
    results = {result_key(run, i): (run, r) for run in runs for i, r in enumerate(run.results)}
    patterns = {t.id: _id_pattern(t.id) for t in analysis.tests}
    by_id: dict[str, list[str]] = {t.id: [] for t in analysis.tests}
    for key, (_, result) in results.items():
        hits = [(m.end() - m.start(), i) for i, p in patterns.items() if (m := p.search(result.name))]
        for length, test_id in hits:
            if length == max(hits)[0]:  # "TC-1.2" must not also count for "TC-1"
                by_id[test_id].append(key)
    claimed = {k for keys in by_id.values() for k in keys} | {k for keys in state.links.values() for k in keys}

    checked = {}
    for test in analysis.tests:
        same_name = [k for k, (_, r) in results.items() if test.nature == TestNature.EXECUTABLE and _short_name(r.name) == _short_name(test.title)]
        linked = [k for k in state.links.get(test.id, []) if k in results]
        found = list(dict.fromkeys([*by_id[test.id], *same_name, *linked]))
        status, reason = _status(test, [results[k] for k in found], state, now)
        suggestions = [] if found else _suggest(test, {k: r.name for k, (_, r) in results.items() if k not in claimed})
        checked[test.id] = Checked(test_id=test.id, status=status, reason=reason, results=found, suggestions=suggestions)
    return checked


def _status(test: TestCase, found: list[tuple[Run, object]], state: TestingState, now: str) -> tuple[TestStatus, str]:
    outcomes = [r.outcome for _, r in found]  # type: ignore[attr-defined]
    if Outcome.FAILED in outcomes:
        return TestStatus.FAIL, f"{outcomes.count(Outcome.FAILED)} of {_count(len(outcomes), 'linked test')} failed."
    if outcomes and Outcome.SKIPPED in outcomes:
        return TestStatus.NOT_RUN, "A linked test was skipped, so this is not proven."
    if outcomes:
        if any(run.fingerprint != now for run, _ in found):
            return TestStatus.NOT_RUN, "It passed earlier, but project files have changed since then. Run it again."
        if any(run.state != RunState.FINISHED for run, _ in found):
            return TestStatus.NOT_RUN, "The run was not completed."
        return TestStatus.PASS, f"{_count(len(outcomes), 'linked test')} ran and passed."
    manual = state.manual.get(test.id)
    if manual and test.nature in (TestNature.MANUAL, TestNature.EXTERNAL):
        word = "passed" if manual.passed else "failed"
        note = f" Your note: {manual.note}" if manual.note else ""
        return (TestStatus.PASS if manual.passed else TestStatus.FAIL), f"You checked it yourself on {manual.when:%d %B %Y}: {word}.{note}"
    reasons = {
        TestStatus.NOT_IMPLEMENTED: "No test in your project is linked to it.",
        TestStatus.NOT_RUN: "Its code is in your document, but no such test ran in your project.",
        TestStatus.MANUAL: "A person has to check this.",
        TestStatus.BLOCKED: "It needs hardware, an outside service or login details.",
    }
    return test.status, reasons.get(test.status, "")


def _suggest(test: TestCase, names: dict[str, str]) -> list[str]:
    mine = words(f"{test.title} {test.expected}")
    scored = []
    for key, name in names.items():
        theirs = words(re.sub(r"(?<=[a-z])(?=[A-Z])|[_.:]", " ", name))
        shared = mine & theirs
        if len(shared) >= 2 and len(shared) / len(theirs) >= 0.5:
            scored.append((len(shared) / len(theirs), key))
    return [key for _, key in sorted(scored, reverse=True)[:3]]


def with_results(analysis: ProjectAnalysis, checked: dict[str, Checked]) -> ProjectAnalysis:
    result = analysis.model_copy(deep=True)
    for test in result.tests:
        if test.id in checked:
            test.status, test.status_reason = checked[test.id].status, checked[test.id].reason
    return result


def missing_for_ready(analysis: ProjectAnalysis, checked: dict[str, Checked], runs: list[Run], suites: list[str], now: str) -> list[str]:
    """What still stands between the project and "ready". Empty means that everything was proven."""
    missing = []
    latest = {r.suite.key: r for r in runs}
    never = [k for k in suites if k not in latest]
    if not suites:
        missing.append("No automated tests were found in the project.")
    if never:
        missing.append(f"Not run yet: {_count(len(never), 'test command')}.")
    if bad := [r for r in latest.values() if r.suite.key in suites and not r.clean]:
        missing.append(f"Did not end cleanly: {_count(len(bad), 'test command')}.")
    if [r for r in latest.values() if r.suite.key in suites and r.fingerprint != now]:
        missing.append("Project files have changed since the last run.")
    for status, text in (
        (TestStatus.FAIL, "Failed"), (TestStatus.NOT_IMPLEMENTED, "No linked test in the project"), (TestStatus.NOT_RUN, "Not proven by a run"),
        (TestStatus.MANUAL, "Still to be checked by a person"), (TestStatus.BLOCKED, "Need hardware, a service or login details"),
    ):
        if count := sum(c.status == status for c in checked.values()):
            missing.append(f"{text}: {_count(count, 'documented test')}.")
    if not analysis.tests:
        missing.append("Your documents describe no tests.")
    return missing
