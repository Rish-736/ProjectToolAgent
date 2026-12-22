"""Works out what the project needs, using only the analysis. No tool is looked up here.

This order matters. First the need, then the tool. Otherwise a popular tool comes first and a
reason is invented for it afterwards.
"""

import re

from app.models.discovery import Need
from app.models.document import SourceRef
from app.models.project import Certainty, ProjectAnalysis, Technology, TestCase, TestNature

_JS_FRAMEWORKS = {
    "Express", "NestJS", "React", "Vue", "Angular", "Svelte", "Next.js", "Nuxt", "React Native", "Electron", "Vite", "Webpack",
}
JS_SERVERS = {"Node.js", "Express", "NestJS", "Next.js", "Nuxt", "Electron"}
JS_PAGES = {"React", "Vue", "Angular", "Svelte", "Next.js", "Nuxt"}
_PY_FRAMEWORKS = {"FastAPI", "Django", "Flask", "Streamlit", "Gradio", "PyTorch", "TensorFlow", "NumPy", "pandas"}
_WEB_PAGES = {"Frontend framework", "Web framework"}
_CODE_TESTS = {"unit", "integration", "functional", "edge case", "validation", "acceptance", "unspecified"}

# What developers may ask for in the context file, and the technology that answers it.
_CAPABILITIES = [
    (re.compile(r"browser (?:automation|test)", re.I), "Playwright", "Control a web browser automatically"),
    (re.compile(r"\bgithub\b", re.I), "GitHub Actions", "Work with GitHub from the coding assistant"),
    (re.compile(r"documentation (?:look-?up|search)|up[- ]to[- ]date doc|look up .{0,30}documentation|\bcontext7\b", re.I), "Context7", "Look up the current documentation of libraries"),
    (re.compile(r"\b(?:pdf|docx)\b", re.I), "PDF and Word files", "Read, create and check PDF and Word files"),
    (re.compile(r"security (?:scan|review|audit|check)|vulnerabilit", re.I), "Security review", "Find security mistakes in new code"),
    (re.compile(r"error (?:monitoring|tracking)", re.I), "Sentry", "See errors that happen while the project runs"),
]


def languages(technologies: list[Technology]) -> set[str]:
    """The registries that fit this project: 'pypi', 'npm', both or neither."""
    names = {t.name for t in technologies}
    found = set()
    if "Python" in names or names & _PY_FRAMEWORKS:
        found.add("pypi")
    if names & {"JavaScript", "TypeScript", "Node.js"} or names & _JS_FRAMEWORKS:
        found.add("npm")
    return found


def _code_tests(analysis: ProjectAnalysis) -> list[TestCase]:
    return [
        t for t in analysis.tests
        if t.category in _CODE_TESTS and t.nature in (TestNature.SPECIFICATION, TestNature.EXECUTABLE)
    ]


def find_needs(analysis: ProjectAnalysis) -> list[Need]:
    used = [t for t in analysis.technologies if not t.ruled_out]
    ruled_out = {t.name for t in analysis.technologies if t.ruled_out}
    names = {t.name for t in used}
    disputed = analysis.disputed
    needs: list[Need] = []

    def add(options: list[str], aspect: str, text: str, reason: str, **extra: object) -> None:
        covered = {name for n in needs if n.aspect == aspect for name in n.technologies}
        options = [o for o in options if o not in ruled_out and o not in covered]
        if options:
            needs.append(Need(id=f"N{len(needs) + 1}", technologies=options, aspect=aspect, text=text, reason=reason, **extra))

    # First, so that a direct request is not hidden behind the general need for the same technology.
    for topic in analysis.topics:
        if topic.key == "tooling":
            for excerpt in topic.excerpts:
                for pattern, technology, text in _CAPABILITIES:
                    if pattern.search(excerpt.text):
                        add([technology], "assistant", text, f"Your context file asks for it: “{excerpt.text[:200]}”", sources=[excerpt.source], requested=True)

    for tech in used:
        related = [r.id for r in analysis.requirements if re.search(rf"(?<!\w){re.escape(tech.name)}(?!\w)", r.text, re.I)]
        common = {
            "sources": tech.sources,
            "requirement_ids": related,
            "only_proposed": tech.certainty in (Certainty.PROPOSED, Certainty.ASSUMPTION),
            "disputed": tech.name in disputed,
            "from_ai": tech.from_ai,
        }
        add([tech.name], "self", f"Use {tech.name}", f"Your documents name it: “{tech.quote}”", **common, planned=True, installed=tech.installed)
        add([tech.name], "driver", f"Connect the program to {tech.name}", f"If the project uses {tech.name}, its code must be able to talk to it.", **common)
        add([tech.name], "assistant", f"Let the coding assistant work with {tech.name}", f"Your documents name {tech.name}. This can help during development, but the project runs without it.", **common)

    def add_tests(options: list[str], text: str, reason: str, tests: list[TestCase], unsure: str = "") -> None:
        """Offer options only when the documents do not already name a tool for the job."""
        if tests and not names & set(options):
            sources: list[SourceRef] = [t.source for t in tests]
            add(
                options, "self", text, reason, unsure=unsure, sources=sources[:5], test_ids=[t.id for t in tests],
                requirement_ids=list(dict.fromkeys(i for t in tests for i in t.requirement_ids)),
            )

    registries = languages(used)
    tests = _code_tests(analysis)
    if "pypi" in registries:
        add_tests(["pytest"], "Run automated tests written in Python", "Your testing file describes tests, and no Python test tool is named.", tests)
    if "npm" in registries:
        add_tests(["Vitest", "Jest"], "Run automated tests written in JavaScript", "Your testing file describes tests, and no JavaScript test tool is named. One of these is enough.", tests, "Only for tests of the JavaScript part. Your documents do not say which part each test checks." if "pypi" in registries else "")
    if "C++" in names and "PlatformIO" not in names:  # PlatformIO has its own test runner
        add_tests(["GoogleTest"], "Run automated tests written in C++", "Your testing file describes tests, and no C++ test tool is named.", tests)
    if any(t.category in _WEB_PAGES for t in used):
        pages = [t for t in analysis.tests if t.category == "end-to-end" or re.search(r"\b(?:browser|web ?page|dashboard|screen|click)", f"{t.title} {t.steps}", re.I)]
        add_tests(["Playwright", "Cypress"], "Test web pages in a real browser", "Some tests check what a user sees on a web page. One of these is enough.", [t for t in pages if t.nature != TestNature.EXTERNAL])
    load = [t for t in analysis.tests if t.category == "performance" and re.search(r"concurrent|\bload\b|simultaneous|\busers\b|requests per|throughput", f"{t.title} {t.steps} {t.expected}", re.I)]
    add_tests([*(["Locust"] if "pypi" in registries else []), "k6"], "Test the project under heavy use", "Some tests check behavior with many users or requests. One of these is enough.", load)
    return needs
