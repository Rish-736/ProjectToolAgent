"""Judging candidates. No website is contacted: the candidates are made here."""

from datetime import UTC, datetime

import pytest

from app import config, storage
from app.analysis.conflict_detector import apply_answers
from app.discovery.needs import find_needs
from app.evaluation.compatibility import Fit, compare, parse_ranges
from app.evaluation.ranking import evaluate
from app.models.discovery import Candidate, Check, Discovery, Evidence, Kind, Need
from app.models.recommendation import Assistant, Verdict
from tests.conftest import run
from tests.test_web import project  # noqa: F401  (a fixture)

NOW = datetime(2026, 12, 22, tzinfo=UTC)
STACK = "# X\n## Technology stack\n"
TESTS = "# T\n## Unit tests\n- Adding two numbers gives the sum\n"
NPM, PYPI = "npm (JavaScript packages)", "PyPI (Python packages)"
BOTH, CLAUDE, CODEX = list(Assistant), [Assistant.CLAUDE], [Assistant.CODEX]


def tool(technology, kind=Kind.PACKAGE, registry=NPM, aspect="self", **extra):
    """A candidate that passed every check, plus the kind of need it answers."""
    values = {
        "name": technology, "technology": technology, "kind": kind, "identifier": f"{technology}-{kind}-{registry}".lower(),
        "registry": registry, "updated": "2026-11-01", "need_ids": [],
        "evidence": [Evidence(claim="It exists", url="https://example.com", result=Check.CONFIRMED)],
    }
    if kind == Kind.MCP:
        values |= {"claude_code": "Should work.", "codex": "Should work."}
    return aspect, Candidate(**(values | extra))


def helper(technology, kind=Kind.MCP, **extra):
    return tool(technology, kind, "registry", "assistant", **extra)


def judge(analysis, *tools, assistants=BOTH):
    needs = find_needs(analysis)
    for aspect, candidate in tools:
        candidate.need_ids = [n.id for n in needs if n.aspect == aspect and candidate.technology in n.technologies]
    discovery = Discovery(created=NOW, needs=needs, candidates=[c for _, c in tools], left_out=[])
    return evaluate(analysis, discovery, assistants)


def result(evaluation, technology, kind=None, registry=None):
    return next(
        r for r in evaluation.items
        if r.candidate.technology == technology and (not kind or r.candidate.kind == kind) and (not registry or r.candidate.registry == registry)
    )


# Versions


@pytest.mark.parametrize(
    ("needed", "version", "fit", "lowest"),
    [
        (">=18", "20", Fit.YES, ""),
        (">= 18", "16", Fit.NO, ""),
        ("^20.19.0 || >=22.12.0", "20", Fit.PARTLY, "20.19"),
        ("^20.19.0 || >=22.12.0", "21", Fit.NO, ""),
        ("^20.19.0 || >=22.12.0", "24", Fit.YES, ""),
        ("^22.12.0 || ^24.0.0 || >=26.0.0", "20", Fit.NO, ""),
        (">=3.9,<4.0", "3.12", Fit.YES, ""),
        (">=3.9,<3.13", "3.13", Fit.NO, ""),
        (">3.12", "3.12", Fit.NO, ""),
        ("<=3.12", "3.12", Fit.YES, ""),
        ("!=3.9.1,>=3.8", "3.9", Fit.YES, ""),
        ("~=3.8", "3.11", Fit.YES, ""),
        ("==3.*", "3.11", Fit.YES, ""),
        ("18.x", "18", Fit.YES, ""),
        ("14 - 16", "15", Fit.YES, ""),
        ("*", "5", Fit.YES, ""),
        (">=3.10", "3", Fit.PARTLY, "3.10"),
        ("some words", "3", Fit.UNKNOWN, ""),
        (">=3", "latest", Fit.UNKNOWN, ""),
    ],
)
def test_version_comparison(needed, version, fit, lowest):
    assert compare(needed, version) == (fit, lowest)


def test_impossible_range_has_no_versions():
    assert parse_ranges(">=3 <2") == []


# The hard rule


def test_without_a_reason_in_the_documents_it_is_rejected_whatever_the_points():
    analysis = run(architecture=STACK + "- Python 3.12\n")
    _, candidate = tool("Popular Thing")
    need = Need(id="N1", technologies=["Popular Thing"], aspect="self", text="t", reason="Everybody uses it")
    candidate.need_ids = ["N1"]
    e = evaluate(analysis, Discovery(created=NOW, needs=[need], candidates=[candidate], left_out=[]), BOTH)
    assert e.items[0].score >= 8 and e.items[0].verdict == Verdict.REJECTED
    assert "Nothing in your documents" in e.items[0].why
    candidate.need_ids = []
    e = evaluate(analysis, Discovery(created=NOW, needs=[], candidates=[candidate], left_out=[]), BOTH)
    assert e.items[0].verdict == Verdict.REJECTED


def test_every_result_has_a_reason_and_points_within_limits():
    analysis = run(architecture=STACK + "- Node.js 22\n- Stripe\n", testing=TESTS)
    e = judge(analysis, tool("Stripe", aspect="driver"), helper("Stripe"), tool("Vitest"), tool("Jest"))
    assert len(e.items) == 4 and all(r.why for r in e.items)
    assert all(0 <= p.points <= p.maximum for r in e.items for p in r.points)
    assert all(sum(p.maximum for p in r.points) == 10 for r in e.items)


# Verdicts


def test_plan_driver_and_service_package():
    analysis = run(architecture=STACK + "- Node.js 22\n- PostgreSQL 16\n- Stripe\n")
    e = judge(analysis, tool("PostgreSQL", Kind.SOFTWARE), tool("PostgreSQL", aspect="driver"), tool("Stripe", aspect="driver"))
    assert result(e, "PostgreSQL", Kind.SOFTWARE).planned
    driver = result(e, "PostgreSQL", Kind.PACKAGE)
    assert (driver.verdict, driver.planned) == (Verdict.ESSENTIAL, False)
    assert result(e, "Stripe").verdict == Verdict.RECOMMENDED


def test_an_idea_and_help_for_it_are_optional():
    analysis = run(architecture=STACK + "- Grafana may be added later\n")
    e = judge(analysis, tool("Grafana", Kind.SOFTWARE), helper("Grafana"))
    assert result(e, "Grafana", Kind.SOFTWARE).verdict == Verdict.OPTIONAL
    assert result(e, "Grafana", Kind.MCP).verdict == Verdict.OPTIONAL
    assert "Only if you decide" in result(e, "Grafana", Kind.MCP).why


def test_help_for_the_assistant_is_optional_unless_the_documents_ask_for_it():
    e = judge(run(architecture=STACK + "- Playwright\n"), helper("Playwright"))
    assert result(e, "Playwright").verdict == Verdict.OPTIONAL
    assert e.pick(Verdict.ESSENTIAL, Verdict.RECOMMENDED, assistant=True) == []
    asked = run(context=STACK + "- Playwright\n## Tooling requirements\n- Browser automation for checking pages\n")
    assert result(judge(asked, helper("Playwright")), "Playwright").verdict == Verdict.RECOMMENDED


def test_open_disagreement_waits_and_the_answer_decides():
    analysis = run(architecture="# X\nWe use Node.js and store data in PostgreSQL.", context="# X\nWe store data in MySQL.")
    tools = [tool("PostgreSQL", aspect="driver"), tool("MySQL", aspect="driver")]
    e = judge(analysis, *tools)
    assert {r.verdict for r in e.items} == {Verdict.WAITING}
    # The same search is judged again after the answer, without a new one.
    needs = find_needs(analysis)
    discovery = Discovery(created=NOW, needs=needs, candidates=[c for _, c in tools], left_out=[])
    e = evaluate(apply_answers(analysis, {analysis.conflicts[0].key: "MySQL"}), discovery, BOTH)
    assert result(e, "MySQL").verdict == Verdict.ESSENTIAL
    assert result(e, "PostgreSQL").verdict == Verdict.REJECTED and "You decided" in result(e, "PostgreSQL").why


def test_outdated_and_abandoned_tools_lose_points_and_are_flagged():
    analysis = run(architecture=STACK + "- Express\n- NestJS\n")
    e = judge(analysis, tool("Express", warnings=["Its publisher marked it as outdated: x"]), tool("NestJS", updated="2023-01-01"))
    express, nest = result(e, "Express"), result(e, "NestJS")
    assert (express.score, nest.score) == (8, 9)
    assert "outdated" in express.attention[0] and "2023-01-01" in nest.attention[0]


# Duplicates


def test_one_test_tool_is_kept_and_the_version_decides():
    def pick(version, extra=""):
        analysis = run(architecture=STACK + f"- Node.js {version}\n{extra}", testing=TESTS)
        e = judge(analysis, tool("Vitest", runs_on="Node.js ^22.12.0 || >=24.0.0"), tool("Jest", runs_on="Node.js >=18"))
        assert [r.verdict for r in e.items] == [Verdict.RECOMMENDED, Verdict.REJECTED]
        return e.items[0].candidate.technology, e.items[1].why

    assert pick("24")[0] == "Vitest"
    assert "Vite, which the project already uses" in pick("24", "- Vite\n")[1]
    assert pick("20") == ("Jest", "Jest does the same job and fits this project better.")


def test_a_test_tool_without_a_rival_is_kept_with_a_warning_when_the_version_is_too_old():
    e = judge(run(architecture=STACK + "- Python 3.8\n", testing=TESTS), tool("pytest", registry=PYPI, runs_on="Python >=3.10"))
    assert e.items[0].verdict != Verdict.ESSENTIAL
    assert "the project uses 3.8" in e.items[0].attention[0]


def test_two_languages_get_one_test_tool():
    analysis = run(architecture=STACK + "- Python 3.12\n- React\n- Node.js 24\n", testing=TESTS)
    e = judge(analysis, tool("pytest", registry=PYPI), tool("Vitest"), tool("Jest"))
    assert result(e, "pytest").verdict == Verdict.RECOMMENDED
    assert result(e, "Vitest").verdict == Verdict.OPTIONAL
    assert result(e, "Jest").verdict == Verdict.REJECTED


def test_same_tool_from_two_registries_is_kept_once():
    analysis = run(architecture=STACK + "- Python\n- Node.js\n- LangChain\n")
    e = judge(analysis, tool("LangChain", registry=PYPI), tool("LangChain", registry=NPM))
    assert [r.verdict for r in e.items] == [Verdict.ESSENTIAL, Verdict.REJECTED]


def test_browser_code_gets_no_database_driver():
    analysis = run(architecture=STACK + "- Python with Django\n- React\n- PostgreSQL\n")
    e = judge(analysis, tool("PostgreSQL", registry=PYPI, aspect="driver"), tool("PostgreSQL", registry=NPM, aspect="driver"))
    assert result(e, "PostgreSQL", registry=PYPI).verdict == Verdict.ESSENTIAL
    assert "web page cannot connect" in result(e, "PostgreSQL", registry=NPM).why


def test_two_server_languages_leave_the_driver_open():
    analysis = run(architecture=STACK + "- Python\n- Node.js\n- PostgreSQL\n")
    e = judge(analysis, tool("PostgreSQL", registry=PYPI, aspect="driver"), tool("PostgreSQL", registry=NPM, aspect="driver"))
    assert {r.verdict for r in e.items} == {Verdict.OPTIONAL}


@pytest.mark.parametrize(
    ("assistants", "kept"),
    [
        (BOTH, [Kind.PLUGIN, Kind.CODEX_SKILL]),  # a plugin is the simplest way in Claude Code
        (CLAUDE, [Kind.PLUGIN]),
        (CODEX, [Kind.CODEX_SKILL]),
        ([], []),
    ],
)
def test_fewest_integrations_for_the_assistants_in_use(assistants, kept):
    analysis = run(architecture=STACK + "- Vercel\n")
    e = judge(
        analysis, helper("Vercel", sign_in="Online servers usually ask you to sign in."),
        helper("Vercel", Kind.PLUGIN), helper("Vercel", Kind.CODEX_SKILL), assistants=assistants,
    )
    assert [r.candidate.kind for r in e.items if r.verdict != Verdict.REJECTED] == kept


def test_two_assistants_without_a_shared_tool_get_one_each():
    e = judge(run(architecture=STACK + "- Netlify\n"), helper("Netlify", Kind.PLUGIN), helper("Netlify", Kind.CODEX_SKILL))
    assert sorted(r.assistants[0] for r in e.items) == ["Claude Code", "Codex"]


# The plan as a whole


def test_two_chosen_tools_for_one_job_are_questioned_not_rejected():
    e = judge(run(architecture=STACK + "- Vite\n- Webpack\n"), tool("Vite"), tool("Webpack"))
    assert {r.verdict for r in e.items} == {Verdict.ESSENTIAL}
    assert "Vite and Webpack" in e.notes[0]


def test_missing_version_is_mentioned_once_with_a_version_that_suits_all():
    e = judge(
        run(architecture=STACK + "- Express\n- Vite\n"),
        tool("Express", runs_on="Node.js >= 18"), tool("Vite", runs_on="Node.js ^20.19.0 || >=22.12.0"),
    )
    assert e.notes == [
        "Your documents do not give a version of Node.js. The packages chosen here work together with "
        "Node.js 20.x from 20.19 or 22.12 and newer."
    ]
    assert not any(r.attention for r in e.items)


def test_nothing_needed_is_a_valid_result():
    e = judge(run(architecture="# X\n## Overview\nA paper notebook.\n"))
    assert e.items == [] and e.notes == []


# In the app


def _store(url, *tools):
    name = url.rsplit("/", 1)[1]
    needs = find_needs(storage.load(name))
    for aspect, candidate in tools:
        candidate.need_ids = [n.id for n in needs if n.aspect == aspect and candidate.technology in n.technologies]
    storage.save_discovery(name, Discovery(created=NOW, needs=needs, candidates=[c for _, c in tools], left_out=[]))


def test_page_report_and_download_agree(client, project):  # noqa: F811
    _store(project, tool("MQTT", aspect="driver", summary="<script>x</script>"), tool("Vitest"), tool("Jest"), tool("Express"))
    page = client.get(f"{project}/tools").text
    assert "Add 2 tools: MQTT, Vitest" in page
    assert "No additional MCP servers, plugins or skills are necessary" in page
    assert "<script>x" not in page
    assert page.count("Architecture PDF, page 1</span>") == 1  # two passages on one page are one source
    report = client.get(f"{project}/report").text
    assert "No additional MCP servers, plugins or skills are necessary" in report
    assert "Vitest: RECOMMENDED" in report and "does the same job" in report
    data = client.get(f"{project}/tools/json")
    assert "tool_recommendations.json" in data.headers["content-disposition"]
    assert {i["candidate"]["technology"]: i["verdict"] for i in data.json()["evaluation"]["items"]}["Jest"] == "REJECTED"


def test_choice_of_assistants_is_saved(client, project):  # noqa: F811
    _store(project, helper("Express"))
    assert "Show 1 optional tool" in client.get(f"{project}/tools").text
    client.post(f"{project}/assistants", data={})
    page = client.get(f"{project}/tools").text
    assert "does not work with an AI coding assistant that you use" in page and "checked>" not in page
    client.post(f"{project}/assistants", data={"assistant": ["Codex"]})
    assert "Chosen for Codex." in client.get(f"{project}/tools").text
    assert client.post(f"{project}/assistants", data={"assistant": ["Something"]}).status_code == 422
    assert client.post("/projects/" + "a" * 16 + "/assistants").status_code == 404


def test_a_search_saved_by_an_older_version_is_ignored(client, project):  # noqa: F811
    (config.OUTPUT_DIR / project.rsplit("/", 1)[1] / "discovery.json").write_text(
        '{"created": "2026-12-22T00:00:00Z", "needs": [{"id": "N1", "text": "t", "reason": "r"}], "candidates": [], "left_out": []}'
    )
    page = client.get(f"{project}/tools")
    assert page.status_code == 200 and "Find tools" in page.text
