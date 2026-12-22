"""Everything the Testing page does, in terms of one analyzed project."""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app import config, storage
from app.execution import test_runner
from app.execution.failure_analyzer import explain
from app.execution.repository_inspector import FolderError, fingerprint, inspect, open_folder
from app.execution.result_mapper import check_tests, missing_for_ready, result_key, with_results
from app.models.project import ProjectAnalysis, TestCase, TestNature, TestStatus
from app.models.testing import Checked, Explanation, Inspection, ManualCheck, Result, Run, Suite, TestingState


@dataclass
class Failure:
    run: Run
    result: Result
    explanation: Explanation
    prompt: str
    documented: list[str]


@dataclass
class View:
    analysis: ProjectAnalysis
    state: TestingState
    inspection: Inspection | None = None
    folder_problem: str = ""
    approvals: dict[str, str] = field(default_factory=dict)
    runs: list[Run] = field(default_factory=list)
    checked: dict[str, Checked] = field(default_factory=dict)
    failures: list[Failure] = field(default_factory=list)
    prompts: dict[str, str] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    running: bool = False
    outdated: set[str] = field(default_factory=set)

    def count(self, status: str) -> int:
        return sum(c.status == status for c in self.checked.values())


def approval(suite: Suite) -> str:
    """Stands for one exact command in one folder, so what runs is what the user saw."""
    return hashlib.sha256("\0".join([suite.key, suite.folder, *suite.command]).encode()).hexdigest()[:24]


def _fill(name: str, values: dict[str, str]) -> str:
    template = (config.PROMPTS_DIR / name).read_text(encoding="utf-8")
    # One pass, so a value that contains {id} is not filled in again.
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group(0)), template)


def _write_prompt(test: TestCase, analysis: ProjectAnalysis, tools: str) -> str:
    texts = {r.id: r.text for r in analysis.requirements}
    return _fill("write_test.md", {
        "id": test.id, "title": test.title, "steps": test.steps or "not described", "expected": test.expected or "not described",
        "requirements": "; ".join(f"{i}: {texts.get(i, '')}" for i in test.requirement_ids) or "none",
        "example": f"{test.id}: {test.title[:50]}", "tool": f"Found in this project: {tools}." if tools else "None was found in this project, so ask which one to use.",
    })


def _failures(view: View, root: Path) -> list[Failure]:
    tests = {t.id: t for t in view.analysis.tests}
    found = []
    for run in view.runs:
        for i, result in enumerate(run.results):
            if result.outcome != "failed":
                continue
            key = result_key(run, i)
            documented = [c.test_id for c in view.checked.values() if key in c.results]
            why = explain(result, root)
            about = "; ".join(f"{t}: {tests[t].title}. Expected: {tests[t].expected or 'not described'}" for t in documented)
            prompt = _fill("fix_failure.md", {
                "name": result.name, "file": result.file or "not reported", "place": why.place or "unknown",
                "description": about or "none in the documents", "details": (result.details or result.message)[:4000],
            })
            found.append(Failure(run, result, why, prompt, documented))
    return found


def view(project_id: str) -> View:
    analysis, state = storage.load(project_id), storage.load_testing(project_id)
    result = View(analysis=analysis, state=state, running=test_runner.current(project_id) is not None)
    now, suites = "", []
    if state.folder:
        try:
            root = open_folder(state.folder)
            result.inspection = inspect(root)
            suites = result.inspection.suites
            now = fingerprint(root)
        except FolderError as exc:
            result.folder_problem = str(exc)
        result.approvals = {s.key: approval(s) for s in suites}
        result.runs = storage.load_runs(project_id)
        result.outdated = {r.suite.key for r in result.runs if r.fingerprint != now}
    if state.folder or state.manual:
        result.checked = check_tests(analysis, result.runs, state, now)
        result.analysis = with_results(analysis, result.checked)
        result.failures = _failures(result, Path(state.folder)) if state.folder else []
        tools = ", ".join(dict.fromkeys(s.tool for s in suites))
        result.prompts = {
            t.id: _write_prompt(t, analysis, tools) for t in analysis.tests
            if result.checked[t.id].status == TestStatus.NOT_IMPLEMENTED or (t.nature == TestNature.EXECUTABLE and not result.checked[t.id].results)
        }
        result.missing = missing_for_ready(analysis, result.checked, result.runs, [s.key for s in suites], now)
    return result


def connect(project_id: str, text: str, trusted: bool) -> None:
    """Raise FolderError when the folder cannot be used."""
    state = storage.load_testing(project_id)
    if test_runner.current(project_id):
        raise FolderError("Tests are running. Wait for them, or stop them first.")
    root = open_folder(text)
    if not trusted:
        raise FolderError("Tick the box to confirm that you trust the code in this folder.")
    if state.folder and Path(state.folder) != root:
        storage.delete_runs(project_id)
        state.links = {}
    state.folder, state.trusted = str(root), True
    storage.save_testing(project_id, state)


def run(project_id: str, approved: list[str]) -> str:
    """Start the approved commands. The answer is empty, or a short word for what went wrong."""
    state = storage.load_testing(project_id)
    if not state.folder or not state.trusted:
        return "changed"
    try:
        root = open_folder(state.folder)
    except FolderError:
        return "changed"
    # The commands are built again here. Only those that are exactly what the user approved may run.
    suites = [s for s in inspect(root).suites if approval(s) in approved and not s.problem]
    if not suites or len(suites) != len(set(approved)):
        return "changed"
    started = test_runner.start(project_id, root, suites, lambda r: storage.save_run(project_id, r))
    return "" if started else "busy"


def stop(project_id: str) -> None:
    if job := test_runner.current(project_id):
        job.stop()


def progress(project_id: str) -> dict[str, Any]:
    job = test_runner.current(project_id)
    if job is None:
        return {"running": False}
    now = next((r for r in job.runs if r.state == "running"), job.runs[-1])
    done = sum(r.state not in ("running", "waiting") for r in job.runs)
    return {
        "running": True, "tool": now.suite.tool, "folder": now.suite.folder, "number": min(done + 1, len(job.runs)), "total": len(job.runs),
        "seconds": round((datetime.now(UTC) - now.started).total_seconds()), "log": job.tail(),
    }


def link(project_id: str, test_id: str, result: str, keep: bool) -> None:
    state = storage.load_testing(project_id)
    known = {result_key(r, i) for r in storage.load_runs(project_id) for i in range(len(r.results))}
    if test_id not in {t.id for t in storage.load(project_id).tests} or (keep and result not in known):
        return
    links = [k for k in state.links.get(test_id, []) if k != result]
    state.links[test_id] = [*links, result] if keep else links
    storage.save_testing(project_id, state)


def record_manual(project_id: str, test_id: str, outcome: str, note: str) -> None:
    """For tests that only a person can do. Automated tests cannot be marked as passed by hand."""
    state = storage.load_testing(project_id)
    test = next((t for t in storage.load(project_id).tests if t.id == test_id), None)
    if test is None or test.nature not in (TestNature.MANUAL, TestNature.EXTERNAL):
        return
    if outcome in ("passed", "failed"):
        state.manual[test_id] = ManualCheck(passed=outcome == "passed", note=" ".join(note.split())[:300], when=datetime.now(UTC))
    else:
        state.manual.pop(test_id, None)
    storage.save_testing(project_id, state)


def test_plan(project_id: str) -> dict[str, Any]:
    shown = view(project_id)
    commands = {r.suite.key: r.suite.shown for r in shown.runs}
    return {
        "project": shown.analysis.name,
        "tests": [
            {
                "id": t.id, "description": t.title, "category": t.category, "form": t.nature, "steps": t.steps,
                "requirements": t.requirement_ids, "link_to_requirements": t.link_certainty, "modules": t.modules,
                "expected_result": t.expected, "status": t.status, "reason": t.status_reason,
                "actual_results": [
                    {"test": r.name, "file": r.file, "outcome": r.outcome, "error": r.message, "command": commands[run.suite.key], "run": run.started.isoformat()}
                    for run in shown.runs for i, r in enumerate(run.results)
                    if t.id in shown.checked and result_key(run, i) in shown.checked[t.id].results
                ],
                "source": t.source.model_dump(mode="json"),
            }
            for t in shown.analysis.tests
        ],
        "requirements_without_a_test": [r.id for r in shown.analysis.untested],
    }
