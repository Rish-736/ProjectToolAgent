"""Building blocks for Markdown output, and the setup guide. The report itself is in final_report.py."""

import re
from collections.abc import Iterable

from app.models.document import SourceRef
from app.models.recommendation import Recommendation
from app.models.setup import SetupPlan, System, Where
from app.models.testing import Run

def safe(text: str) -> str:
    """Document text is untrusted, so it must not add HTML, links or table columns to the report."""
    text = " ".join(text.split()).replace("\\", "\\\\")
    for char in "|<>[]`*_#":
        text = text.replace(char, f"\\{char}" if char not in "<>" else {"<": "&lt;", ">": "&gt;"}[char])
    return text


def refs(sources: Iterable[SourceRef]) -> str:
    return "; ".join(dict.fromkeys(f"{s.doc.label}, {s.where}" for s in sources))


def table(headers: list[str], rows: Iterable[list[str]]) -> list[str]:
    lines = [f"| {' | '.join(headers)} |", f"|{'---|' * len(headers)}"]
    lines += [f"| {' | '.join(safe(c) or '-' for c in row)} |" for row in rows]
    return [*lines, ""]


def tool_details(r: Recommendation) -> list[str]:
    c = r.candidate
    out = [f"### {safe(c.name)}: {r.verdict}, {r.score} of 10 points", "", safe(r.why), ""]
    facts = [
        ("Type", c.kind), ("Exact name", c.identifier), ("Listed in", c.registry), ("Version", c.version),
        ("Last update", c.updated), ("License", c.license), ("Runs on", c.runs_on),
        ("Chosen for", ", ".join(r.assistants)), ("Sign-in", c.sign_in),
    ]
    out += [f"- {label}: {safe(value)}" for label, value in facts if value]
    out += [f"- {label}: <{link}>" for label, link in (("Website", c.docs_url), ("Source code", c.repo_url)) if link]
    links = list(dict.fromkeys(i for n in r.needs for i in (*n.requirement_ids, *n.test_ids)))
    if links:
        out.append(f"- Related requirements and tests: {safe(', '.join(links))}")
    sources = [s for n in r.needs for s in n.sources]
    if sources:
        out.append(f"- Based on: {refs(sources)}")
    out += [f"- **Look at this:** {safe(text)}" for text in r.attention]
    out += ["", *table(["Criterion", "Points", "Reason"], [[p.criterion, f"{p.points} of {p.maximum}", p.reason] for p in r.points])]
    out += ["Checked:", ""] + [f"- {e.result}: {safe(e.claim)}. {safe(e.detail)} <{e.url}>" for e in c.evidence]
    return [*out, ""]


def run_details(runs: list[Run]) -> list[str]:
    out = table(
        ["Tool", "Folder", "Command", "When (UTC)", "State", "Passed", "Failed", "Skipped"],
        [
            [
                r.suite.tool, r.suite.folder, r.suite.shown, f"{r.started:%d %B %Y, %H:%M}",
                r.state + (f", exit code {r.exit_code}" if r.exit_code else ""),
                str(r.count("passed")), str(r.count("failed")), str(r.count("skipped")),
            ]
            for r in runs
        ],
    )
    for run in runs:
        if run.problem:
            out += [f"{run.suite.tool} in {safe(run.suite.folder)}: {safe(run.problem)}", ""]
        for result in run.results:
            if result.outcome == "failed":
                out += [f"### Failed: {safe(result.name)}", "", f"File: {safe(result.file) or 'not reported'}", "", *fence(result.details or result.message)]
    return out


def fence(text: str, language: str = "") -> list[str]:
    marks = "`" * max(3, max((len(m) for m in re.findall(r"`+", text)), default=0) + 1)
    return [f"{marks}{language}", text.rstrip("\n"), marks, ""]


def setup_steps(plan: SetupPlan, keys: set[str] | None = None) -> list[str]:
    """Steps keep the number they have on the Setup page. keys limits the output to some sections."""
    out: list[str] = []
    language = "powershell" if plan.system == System.WINDOWS else "bash"
    number = 0
    for section in plan.sections:
        wanted = keys is None or section.key in keys
        if wanted:
            out += [f"### {section.title}", "", safe(section.intro), ""]
        for step in section.steps:
            number += 1
            if not wanted:
                continue
            out += [f"#### Step {number}: {safe(step.title)}", ""]
            if step.skip_when:
                out += [f"Skip this step if {safe(step.skip_when)}.", ""]
            out += [safe(step.what), "", f"- **Why:** {safe(step.why)}", f"- **Where:** {step.where}", ""]
            for link in step.links:
                out += [f"<{link}>", ""]
            if step.file_name:
                out += [f"Content of `{step.file_name}`:", ""]
            shell = language if step.where in (Where.TERMINAL, Where.PROJECT) else ""
            for command in step.commands:
                out += fence(command, shell)
            out += [f"**You should see:** {safe(step.expect)}", ""]
            if step.check:
                place = f" ({step.check_where})" if step.check_where else ""
                out += [f"**Check it**{place}:", "", *fence(step.check, shell if step.check_where != Where.CLAUDE else "")]
                out += [f"**You should see:** {safe(step.check_expect)}", ""]
            out += [f"**If it does not work:** {safe(step.if_it_fails)}", ""]
    return out


def setup_files(plan: SetupPlan) -> list[str]:
    out: list[str] = []
    for name, content in plan.files.items():
        out += [f"### File {name}", "", *fence(content)]
    return out


def setup_blockers(plan: SetupPlan) -> list[str]:
    if not plan.blockers:
        return []
    return ["**Decide these first. The answers change the instructions:**", "", *(f"- {safe(b)}" for b in plan.blockers), ""]


def build_setup_guide(name: str, plan: SetupPlan) -> str:
    return "\n".join([f"# Setup guide: {safe(name)}", "", f"Written for {plan.system}. ProjectToolAgent has not run any of these steps.", "", *setup_blockers(plan), *setup_steps(plan), *setup_files(plan)])
