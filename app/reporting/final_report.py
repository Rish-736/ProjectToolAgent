"""PROJECT_SETUP_AND_VALIDATION_REPORT.md with the 21 sections of the specification.

Each section says plainly when something is not known yet. An empty section would look like "nothing
to worry about".
"""

import re
from collections import Counter

from app.analysis.architecture_analyzer import visible_excerpts
from app.analysis.conflict_detector import KEEP_ALL
from app.execution.testing import View
from app.models.discovery import Discovery, Kind
from app.models.project import Certainty
from app.models.recommendation import Assistant, Evaluation, Recommendation, Verdict
from app.models.setup import SetupPlan
from app.reporting.report_generator import (
    refs,
    run_details,
    safe,
    setup_blockers,
    setup_files,
    setup_steps,
    table,
    tool_details,
)

REPORT_NAME = "PROJECT_SETUP_AND_VALIDATION_REPORT.md"
_NO_SEARCH = "Not known yet. Choose “Find tools” in ProjectToolAgent and download this report again."
_GOOD = (Verdict.ESSENTIAL, Verdict.RECOMMENDED)
_NAMES = [
    "Executive project summary", "Architecture analysis", "Extracted requirements", "Technology stack", "Existing dependencies",
    "Missing dependencies", "Essential package recommendations", "Recommended MCP servers", "Claude Code integrations",
    "Codex integrations", "AI coding skills", "Rejected recommendations and reasons", "Compatibility analysis",
    "Official installation links", "Installation commands", "Configuration instructions", "Environment variable requirements",
    "Testing strategy", "Requirement-to-test mapping", "Potential implementation risks", "Pre-development checklist",
]


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _package_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


class _Report:
    def __init__(self, view: View, discovery: Discovery | None, evaluation: Evaluation | None, plan: SetupPlan | None) -> None:
        self.view, self.a = view, view.analysis
        self.discovery, self.evaluation, self.plan = discovery, evaluation, plan

    def mark(self, text: str, *names: str, ai: bool = False) -> str:
        return text + (" (AI)" if ai else "") + (" (DISPUTED)" if self.a.disputed & set(names) else "")

    def pick(self, *verdicts: str, kinds: tuple[str, ...], assistant: Assistant | None = None) -> list[Recommendation]:
        items = self.evaluation.pick(*verdicts, planned=False) if self.evaluation else []
        return [r for r in items if r.candidate.kind in kinds and (assistant is None or assistant in r.assistants)]

    def tools(self, items: list[Recommendation], empty: str) -> list[str]:
        if self.evaluation is None:
            return [_NO_SEARCH, ""]
        return [line for item in items for line in tool_details(item)] or [empty, ""]

    # 1 to 4: what the documents say

    def summary(self) -> list[str]:
        a, view = self.a, self.view
        about = next((t.excerpts[0] for t in a.topics if t.key in ("overview", "objectives") and t.excerpts), None)
        out = [safe(about.text) + f" ({refs([about.source])})" if about else "The documents contain no description of the project.", ""]
        passed, failed = view.count("PASS"), view.count("FAIL")
        facts = [
            f"Found in {_count(len(a.documents), 'document')}: {_count(len(a.requirements), 'requirement')}, {_count(len(a.modules), 'module')} and {_count(len(a.tests), 'test')}.",
            f"Not settled yet: {_count(len(a.open_conflicts), 'disagreement')} between the documents.",
        ]
        if self.evaluation:
            add = self.evaluation.pick(*_GOOD, planned=False)
            facts.append("Tools to add: " + (", ".join(r.candidate.name for r in add) if add else "none. The plan is complete") + ".")
        facts.append(
            f"Tests: {passed} passed, {failed} failed, {len(a.tests) - passed - failed} not proven." if view.runs
            else "No test of the project has been run."
        )
        out += [f"- {safe(f)}" for f in facts] + [""]
        if view.runs:
            out += ["**Every documented test passed.**" if not view.missing else "**The project is not ready yet.** See section 21.", ""]
        if a.name_certainty != Certainty.DOCUMENTED:
            out += ["The project name comes from a document title, because no document states it.", ""]
        if a.ai_model:
            out += [f"The AI model {safe(a.ai_model)} helped to read the documents. What it added is marked (AI).", "", *(f"- {safe(n)}" for n in a.ai_notes), ""]
        return out

    def architecture(self) -> list[str]:
        out: list[str] = []
        for topic in self.a.topics:
            if topic.excerpts and topic.key != "risks":
                out += [f"### {topic.title}", ""]
                out += [f"- {safe(self.mark(e.text, ai=e.from_ai))} ({refs([e.source])})" for e in visible_excerpts(topic)]
                if hidden := len(topic.excerpts) - len(visible_excerpts(topic)):
                    out.append(f"- More passages: {hidden}. They are in project\\_analysis.json.")
                out.append("")
        out += ["### Modules", ""]
        rows = [[self.mark(m.name, ai=m.from_ai), m.description, ", ".join(m.mentions), refs(m.sources)] for m in self.a.modules]
        return out + (table(["Module", "What it does", "May depend on", "Source"], rows) if rows else ["No modules were found.", ""])

    def requirements(self) -> list[str]:
        rows = [
            [r.id, self.mark(r.text, r.id, r.text, ai=r.from_ai), r.kind, r.priority, r.certainty, refs(r.sources)]
            for r in self.a.requirements
        ]
        if not rows:
            return ["No requirements were found.", ""]
        note = "IDs that start with AUTO or AI were given by ProjectToolAgent, because the document has none."
        return [note, "", *table(["ID", "Requirement", "Kind", "Priority", "Certainty", "Source"], rows)]

    def stack(self) -> list[str]:
        used = [t for t in self.a.technologies if not t.ruled_out]
        dropped = [t for t in self.a.technologies if t.ruled_out]
        rows = [[self.mark(t.name, t.name, ai=t.from_ai), t.version or "not stated", t.category, t.certainty, refs(t.sources)] for t in used]
        out = table(["Technology", "Version", "Category", "Certainty", "Source"], rows) if rows else ["No technologies were found.", ""]
        if dropped:
            out += ["### Not to be used", "", *(f"- {safe(t.name)}: “{safe(t.quote)}” ({refs(t.sources)})" for t in dropped), ""]
        return out

    # 5 and 6: what is there and what is not

    def existing(self) -> list[str]:
        out: list[str] = []
        installed = [t for t in self.a.technologies if t.installed]
        if installed:
            out += ["Already installed, according to the documents:", "", *(f"- {safe(t.name)}" for t in installed), ""]
        inspection = self.view.inspection
        if inspection:
            rows = [[name, version or "any", part.language, part.folder] for part in inspection.parts for name, version in part.packages.items()]
            out += ["Packages listed in the connected project folder:", ""]
            out += table(["Package", "Requested version", "Language", "Folder"], rows) if rows else ["None.", ""]
        elif not installed:
            out += ["Not known. The documents name no installed packages, and no project folder is connected.", ""]
        return out

    def missing(self) -> list[str]:
        if self.evaluation is None:
            return [_NO_SEARCH, ""]
        inspection = self.view.inspection
        present = {_package_name(n) for part in inspection.parts for n in part.packages} if inspection else set()
        rows = [
            [r.candidate.identifier, r.candidate.registry, "in your documents" if r.planned else r.verdict.lower()]
            for r in self.evaluation.pick(*_GOOD)
            if r.candidate.kind == Kind.PACKAGE and not r.installed and _package_name(r.candidate.identifier) not in present
        ]
        note = "Compared with the package lists of the connected folder." if inspection else "No project folder is connected, so this lists every package that is needed and not marked as installed."
        return [note, "", *(table(["Package", "Registry", "Why"], rows) if rows else ["Nothing is missing.", ""])]

    # 7 to 14: tools

    def compatibility(self) -> list[str]:
        if self.evaluation is None:
            return [_NO_SEARCH, ""]
        out = [f"- {safe(n)}" for n in self.evaluation.notes]
        out += [f"- {safe(r.candidate.name)}: {safe(' '.join(r.attention))}" for r in self.evaluation.pick(*_GOOD) if r.attention]
        out = [*(out or ["No problems were found."]), ""]
        rows = [[r.candidate.name, r.candidate.version, r.candidate.runs_on or "not stated", r.candidate.updated or "not stated"] for r in self.evaluation.pick(*_GOOD) if r.candidate.version]
        return out + (table(["Tool", "Newest version", "Runs on", "Last update"], rows) if rows else [])

    def links(self) -> list[str]:
        if self.evaluation is None or self.discovery is None:
            return [_NO_SEARCH, ""]
        out = []
        for r in self.evaluation.pick(*_GOOD, Verdict.OPTIONAL):
            addresses = list(dict.fromkeys(x for x in (r.candidate.docs_url, r.candidate.repo_url) if x))
            if addresses:
                state = "" if r.candidate.verified else " (not fully verified)"
                out.append(f"- {safe(r.candidate.name)}{state}: " + ", ".join(f"<{x}>" for x in addresses))
        out += ["", f"Checked on {self.discovery.created:%d %B %Y}.", ""]
        if self.discovery.left_out:
            out += ["Not looked up:", "", *(f"- {safe(x.name)}: {safe(x.reason)}" for x in self.discovery.left_out), ""]
        return out

    def rejected(self) -> list[str]:
        if self.evaluation is None:
            return [_NO_SEARCH, ""]
        rows = [[r.candidate.name, r.candidate.kind, f"{r.score} of 10", r.why] for r in self.evaluation.pick(Verdict.REJECTED)]
        waiting = [r.candidate.name for r in self.evaluation.pick(Verdict.WAITING)]
        out = table(["Tool", "Type", "Points", "Reason"], rows) if rows else ["Nothing was rejected.", ""]
        if waiting:
            out += [f"Not judged yet, because the documents disagree: {safe(', '.join(waiting))}.", ""]
        return out

    # 15 to 17: setup

    def commands(self) -> list[str]:
        if self.plan is None:
            return [_NO_SEARCH, ""]
        note = f"Written for {self.plan.system}. You run every command yourself."
        return [note, "", *setup_blockers(self.plan), *setup_steps(self.plan, {"prepare", "python", "javascript", "claude", "codex"})]

    def configuration(self) -> list[str]:
        if self.plan is None:
            return [_NO_SEARCH, ""]
        return [*setup_steps(self.plan, {"settings", "others"}), *setup_files(self.plan)] or ["Nothing has to be configured.", ""]

    def variables(self) -> list[str]:
        if self.plan is None:
            return [_NO_SEARCH, ""]
        rows = [[s.name, s.what, s.used_by, s.place] for s in self.plan.settings]
        if not rows:
            return ["No environment variables are known to be needed.", ""]
        return [*table(["Name", "What it is", "Used by", "Where to keep it"], rows), "This report never contains values. Do not write private keys into documents.", ""]

    # 18 and 19: tests

    def strategy(self) -> list[str]:
        tests = self.a.tests
        out: list[str] = []
        if tests:
            count = Counter((t.category, t.nature) for t in tests)
            out += table(["Category", "Form", "Tests"], [[c, n, str(k)] for (c, n), k in sorted(count.items())])
        else:
            out += ["The documents describe no tests.", ""]
        inspection = self.view.inspection
        if inspection:
            out += ["Test commands found in the project folder:", ""]
            out += [f"- {s.tool} in {'the main folder' if s.folder == '.' else safe(s.folder)}: {safe(s.problem or s.shown)}" for s in inspection.suites] or ["- None."]
            out += [f"- {safe(n)}" for n in inspection.notes] + [""]
        else:
            out += ["No project folder is connected, so no test has been run.", ""]
        if self.view.runs:
            out += ["### Test runs", "", *run_details(self.view.runs)]
        return out

    def mapping(self) -> list[str]:
        out: list[str] = []
        if self.a.tests:
            out += ["PASS means that a linked test really ran and passed, or that a person confirmed it. The reason says which.", ""]
            rows = [
                [
                    t.id, self.mark(t.title, ai=t.from_ai), ", ".join(t.requirement_ids) + (" (suggested)" if t.link_certainty == Certainty.INFERRED else ""),
                    ", ".join(t.modules), t.status, t.status_reason or "Not run.", self.mark(t.expected, t.id) or "not stated", refs([t.source]),
                ]
                for t in self.a.tests
            ]
            out += table(["Test", "Description", "Requirements", "Modules", "Status", "Reason", "Expected result", "Source"], rows)
        out += ["### Requirements without a test", ""]
        return [*out, *([f"- {safe(r.id)}: {safe(r.text)}" for r in self.a.untested] or ["None."]), ""]

    # 20 and 21

    def risks(self) -> list[str]:
        out = ["### Disagreements between the documents", ""]
        for c in self.a.conflicts:
            answer = "all of these are true" if c.answer == KEEP_ALL else safe(c.answer or "")
            out += [f"- **{safe(self.mark(c.topic, ai=c.from_ai))}: {'resolved by you: ' + answer if c.answer else 'NOT SETTLED'}**"]
            out += [f"  - {safe(o.label)} ({refs([o.source])})" for o in c.options]
        if not self.a.conflicts:
            out.append("None were found.")
        out += ["", "### Missing or undecided", ""]
        for g in self.a.gaps:
            where = f" ({refs([g.source])})" if g.source else ""
            out.append(f"- {'**Important.** ' if g.critical else ''}{safe(self.mark(g.message, ai=g.from_ai))}{where} {safe(g.advice)}")
        if not self.a.gaps:
            out.append("Nothing was found.")
        known = next((t.excerpts for t in self.a.topics if t.key == "risks"), [])
        if known:
            out += ["", "### Risks named in the documents", "", *(f"- {safe(e.text)} ({refs([e.source])})" for e in known)]
        problems = [(d.kind.label, w) for d in self.a.documents for w in d.warnings]
        if problems:
            out += ["", "### Problems while reading the documents", "", *(f"- {label}: {safe(w)}" for label, w in problems)]
        return [*out, ""]

    def checklist(self) -> list[str]:
        a, view = self.a, self.view
        kinds = {d.kind for d in a.documents}
        points = [
            ("Architecture PDF and testing file are uploaded", {"architecture", "testing"} <= kinds),
            ("All disagreements between the documents are settled", not a.open_conflicts),
            ("No important information is missing", not any(g.critical for g in a.gaps)),
            ("Every requirement has a test", bool(a.requirements) and not a.untested),
            ("Tools were looked up and judged", self.evaluation is not None),
            ("No tool waits for a decision", self.evaluation is not None and not self.evaluation.pick(Verdict.WAITING)),
            ("The project folder is connected", view.inspection is not None),
        ]
        out = [f"- [{'x' if done else ' '}] {text}" for text, done in points]
        out += [
            "- [ ] The setup steps in sections 15 and 16 are done (ProjectToolAgent cannot see this)",
            "- [ ] No private key is in the documents or in Git (check this yourself)", "",
        ]
        if view.runs:
            out += ["### Before you call the project finished", ""]
            out += [f"- [ ] {safe(m)}" for m in view.missing] or ["- [x] Every documented test is proven"]
            out.append("")
        return out

    def appendix(self) -> list[str]:
        rows = [[d.kind.label, d.filename, str(d.requirements), str(d.modules), str(d.technologies), str(d.tests)] for d in self.a.documents]
        return [
            "## Appendix: how to read this report", "",
            *table(["Document", "File", "Requirements", "Modules", "Technologies", "Tests"], rows),
            "- **documented**: a document says it plainly.",
            "- **inferred**: worked out by ProjectToolAgent. Check it.",
            "- **proposed**: a document mentions it as an idea or option.",
            "- **assumption**: a document calls it an assumption.",
            "- **DISPUTED**: the documents disagree and nobody has decided yet.", "",
        ]

    def build(self) -> str:
        skills = (Kind.CLAUDE_SKILL, Kind.CODEX_SKILL)
        helpers = (Kind.MCP, Kind.PLUGIN, *skills)
        none = "No additional MCP servers, plugins or skills are necessary for this project."
        packages = self.pick(*_GOOD, kinds=(Kind.PACKAGE, Kind.SOFTWARE))
        optional = self.pick(Verdict.OPTIONAL, kinds=(Kind.PACKAGE, Kind.SOFTWARE, *helpers))
        essential = self.tools(packages, "Nothing has to be added to what your documents already chose.")
        if optional:
            essential += ["### Optional", "", *(f"- {safe(r.candidate.name)} ({r.candidate.kind}): {safe(r.why)}" for r in optional), ""]
        contents = [
            self.summary(), self.architecture(), self.requirements(), self.stack(), self.existing(), self.missing(), essential,
            self.tools(self.pick(*_GOOD, kinds=(Kind.MCP,)), none),
            self.short(self.pick(*_GOOD, kinds=helpers, assistant=Assistant.CLAUDE), none),
            self.short(self.pick(*_GOOD, kinds=helpers, assistant=Assistant.CODEX), none),
            self.tools(self.pick(*_GOOD, kinds=skills), "No skill is necessary for this project."),
            self.rejected(), self.compatibility(), self.links(), self.commands(), self.configuration(), self.variables(),
            self.strategy(), self.mapping(), self.risks(), self.checklist(),
        ]
        out = [f"# Project setup and validation report: {safe(self.a.name)}", "", f"Created by ProjectToolAgent. The documents were analyzed on {self.a.created:%d %B %Y, %H:%M} UTC.", "", "## Contents", ""]
        out += [f"{i}. {name}" for i, name in enumerate(_NAMES, 1)] + [""]
        for i, (name, content) in enumerate(zip(_NAMES, contents, strict=True), 1):
            out += [f"## {i}. {name}", "", *content]
        return "\n".join([*out, *self.appendix()])

    def short(self, items: list[Recommendation], empty: str) -> list[str]:
        if self.evaluation is None:
            return [_NO_SEARCH, ""]
        return [*([f"- {safe(r.candidate.name)} ({r.candidate.kind}): {safe(r.why)} The commands are in section 15." for r in items] or [empty]), ""]


def build_report(view: View, discovery: Discovery | None, evaluation: Evaluation | None, plan: SetupPlan | None) -> str:
    return _Report(view, discovery, evaluation, plan).build()
