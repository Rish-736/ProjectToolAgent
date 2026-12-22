"""Finds tools that would do the same job, and keeps one of them."""

from collections import defaultdict
from collections.abc import Callable

from app.discovery.needs import JS_PAGES
from app.models.discovery import Candidate, Kind, Need
from app.models.project import ProjectAnalysis
from app.models.recommendation import ASSISTANT_KINDS, Assistant

# Why one option is preferred when several would do and none has more points.
_PREFERENCE = {
    "Vitest": "it runs TypeScript and modern JavaScript without extra setup",
    "Playwright": "it can test in Chromium, Firefox and WebKit, the engine of Safari",
    "Locust": "its tests are written in Python, which the project already uses",
}
_SAME_JOB = [
    ({"Vite", "Webpack"}, "prepare the web pages for the browser"),
    ({"Vitest", "Jest"}, "run JavaScript tests"),
    ({"Playwright", "Cypress", "Selenium"}, "test web pages in a browser"),
    ({"k6", "Locust", "JMeter"}, "test the project under heavy use"),
    ({"Tailwind CSS", "Bootstrap", "Material UI"}, "style web pages"),
    ({"Redis", "Memcached"}, "keep data ready for fast access"),
    ({"RabbitMQ", "Kafka", "ZeroMQ"}, "pass messages between programs"),
    ({"npm", "pnpm"}, "install JavaScript packages"),
    ({"SQLAlchemy", "Prisma", "TypeORM"}, "work with a database from code"),
]


def duplicates_in_plan(analysis: ProjectAnalysis) -> list[str]:
    """Two chosen tools can do one job for a good reason, so this is a question and not a rejection."""
    names = {t.name for t in analysis.technologies if not t.ruled_out and t.certainty == "documented"}
    return [
        f"Your documents name {' and '.join(sorted(both))}. Both can {job}. Keep one, unless there is a reason for two."
        for group, job in _SAME_JOB
        if len(both := names & group) > 1
    ]


def works_with(candidate: Candidate) -> set[Assistant]:
    if candidate.kind == Kind.MCP:
        return {Assistant.CLAUDE, Assistant.CODEX} if candidate.claude_code.startswith("Should work") else set()
    return {Assistant.CODEX} if candidate.kind == Kind.CODEX_SKILL else {Assistant.CLAUDE}


def choose_for_assistants(
    options: list[Candidate], assistants: set[Assistant], score: Callable[[Candidate], int]
) -> dict[int, set[Assistant]]:
    """The fewest tools that cover every assistant in use. Maps the position of each kept option to its assistants."""
    chosen: dict[int, set[Assistant]] = {}
    missing = set(assistants)
    # In Claude Code a plugin is a single command, so it is preferred when there is one.
    plugin = next((i for i, o in enumerate(options) if o.kind == Kind.PLUGIN), None)
    if plugin is not None and Assistant.CLAUDE in missing:
        chosen[plugin] = {Assistant.CLAUDE}
        missing.discard(Assistant.CLAUDE)
    order = [Kind.MCP, Kind.PLUGIN, Kind.CLAUDE_SKILL, Kind.CODEX_SKILL]
    while missing:
        best = max(
            range(len(options)),
            key=lambda i: (len(works_with(options[i]) & missing), score(options[i]), -order.index(options[i].kind)),
            default=None,
        )
        if best is None or not works_with(options[best]) & missing:
            break
        chosen[best] = works_with(options[best]) & missing
        missing -= chosen[best]
    return chosen


def remove_duplicates(
    options: list[tuple[Candidate, list[Need]]],
    analysis: ProjectAnalysis,
    assistants: set[Assistant],
    score: Callable[[Candidate], int],
) -> tuple[dict[int, str], dict[int, set[Assistant]]]:
    """Return why each duplicate was dropped, and which assistants each kept AI integration serves."""
    dropped: dict[int, str] = {}
    serves: dict[int, set[Assistant]] = {}
    names = {t.name for t in analysis.technologies if not t.ruled_out}

    helpers: dict[str, list[int]] = defaultdict(list)
    same_need: dict[str, list[int]] = defaultdict(list)
    for i, (candidate, needs) in enumerate(options):
        if candidate.kind in ASSISTANT_KINDS:
            helpers[candidate.technology].append(i)
        else:
            for need in needs:
                if need.aspect == "self":
                    same_need[need.id].append(i)

    for technology, positions in helpers.items():
        chosen = choose_for_assistants([options[i][0] for i in positions], assistants, score)
        kept = {positions[k]: v for k, v in chosen.items()}
        serves |= kept
        for i in positions:
            if i in kept:
                continue
            useful = works_with(options[i][0]) & assistants
            others = [options[k][0].name for k in kept if kept[k] & useful]
            if others:
                dropped[i] = f"{' and '.join(others)} already covers {technology}. One tool for it is enough."
            else:
                dropped[i] = "It does not work with an AI coding assistant that you use."

    for positions in same_need.values():
        if len(positions) < 2:
            continue

        def rank(i: int) -> tuple[int, bool, bool, int]:
            candidate = options[i][0]
            native = candidate.technology == "Vitest" and "Vite" in names
            page_tool = "npm" in candidate.registry and bool(names & JS_PAGES)
            return score(candidate), native, page_tool, -positions.index(i)

        winner = max(positions, key=rank)
        best = options[winner][0]
        for i in positions:
            loser = options[i][0]
            if i == winner:
                continue
            if loser.technology == best.technology:
                dropped[i] = f"{best.identifier} from {best.registry} is the same tool. One of the two is enough."
            elif score(best) > score(loser):
                dropped[i] = f"{best.name} does the same job and fits this project better."
            elif best.technology == "Vitest" and "Vite" in names:
                dropped[i] = "Vitest does the same job and shares its settings with Vite, which the project already uses."
            else:
                reason = _PREFERENCE.get(best.technology, "one tool is enough")
                dropped[i] = f"{best.name} does the same job. It was kept because {reason}."
    return dropped, serves
