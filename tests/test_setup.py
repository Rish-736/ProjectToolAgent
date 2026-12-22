"""Setup instructions. No command is run and no website is contacted."""

import json
import re
import tomllib

import httpx2
import pytest

from app import config
from app.discovery import registries
from app.discovery.registries import find_connection
from app.discovery.web import Web
from app.evaluation.compatibility import suitable_version
from app.models.discovery import Kind, PastVersion
from app.models.recommendation import Assistant
from app.models.setup import System, Where
from app.setup.planner import plan_setup, selection_key
from tests.conftest import run
from tests.test_evaluation import NPM, PYPI, STACK, TESTS, _store, helper, judge, tool
from tests.test_web import project  # noqa: F401  (a fixture)


def plan(analysis, *tools, choices=None, system=System.WINDOWS, assistants=tuple(Assistant)):
    return plan_setup(analysis, judge(analysis, *tools, assistants=list(assistants)), choices or {}, system)


def commands(result):
    return [c for s in result.sections for step in s.steps for c in step.commands]


def package(name, technology, registry, **extra):
    return tool(technology, identifier=name, registry=registry, **({"version": "4.5.6"} | extra))


# Packages


def test_python_commands_use_the_projects_own_environment():
    analysis = run(architecture=STACK + "- Python 3.12\n- Django 5.2\n", testing=TESTS)
    found = commands(plan(analysis, package("Django", "Django", PYPI), package("pytest", "pytest", PYPI)))
    assert "python -m venv .venv" in found
    assert r'.venv\Scripts\python -m pip install "Django==5.2.*"' in found  # the version from the document
    assert r".venv\Scripts\python -m pip install pytest==4.5.6" in found  # the version that was checked
    unix = commands(plan(analysis, package("Django", "Django", PYPI), system=System.UNIX))
    assert '.venv/bin/python -m pip install "Django==5.2.*"' in unix and "python3 -m venv .venv" in unix


def test_javascript_commands_are_quoted_and_test_tools_are_kept_apart():
    analysis = run(architecture=STACK + "- Node.js 22\n- Express\n", testing=TESTS)
    found = commands(plan(analysis, package("express", "Express", NPM), package("@scope/vitest", "Vitest", NPM)))
    assert 'npm install "express@4.5.6"' in found
    assert 'npm install --save-dev "@scope/vitest@4.5.6"' in found


def test_an_official_starter_replaces_single_packages():
    analysis = run(architecture=STACK + "- Node.js 22\n- Vite\n- React\n- Express\n")
    result = plan(analysis, *(package(n.lower(), n, NPM) for n in ("Vite", "React", "Express")))
    found = commands(result)
    assert "npm create vite@latest" in found
    installs = [c for c in found if c.startswith("npm install")]
    assert installs == ['npm install "express@4.5.6"']


def test_an_older_version_is_used_when_the_newest_does_not_run():
    analysis = run(architecture=STACK + "- Node.js 18\n- Express\n")
    past = [PastVersion(version="4.0.0", runs_on="Node.js >=20"), PastVersion(version="3.9.1", runs_on="Node.js >=16")]
    aspect, candidate = package("express", "Express", NPM, runs_on="Node.js >=22", past_versions=past)
    assert suitable_version(candidate, analysis) == "3.9.1"
    result = plan(analysis, (aspect, candidate))
    assert 'npm install "express@3.9.1"' in commands(result)
    assert any("not the newest version" in s.what for x in result.sections for s in x.steps)


def test_installed_rejected_and_unselected_tools_are_left_out():
    analysis = run(
        context=STACK + "\n| Technology | Status |\n|---|---|\n| Express | ALREADY INSTALLED |\n| Node.js | CONFIRMED |\n", testing=TESTS
    )
    tools = [package("express", "Express", NPM), package("vitest", "Vitest", NPM), package("jest", "Jest", NPM)]
    text = " ".join(commands(plan(analysis, *tools)))
    assert "vitest" in text and "express" not in text and "jest" not in text
    choices = {selection_key(tools[1][1]): False, selection_key(tools[2][1]): True}
    text = " ".join(commands(plan(analysis, *tools, choices=choices)))
    assert "vitest" not in text and "jest" not in text  # a choice cannot bring back a rejected tool


def test_optional_tools_appear_only_when_chosen():
    analysis = run(architecture=STACK + "- Netlify\n")
    aspect, candidate = helper("Netlify", Kind.PLUGIN, identifier="netlify@market")
    assert not any("/plugin" in c for c in commands(plan(analysis, (aspect, candidate))))
    assert "/plugin install netlify@market" in commands(plan(analysis, (aspect, candidate), choices={selection_key(candidate): True}))


# Every step is complete


def test_every_step_answers_the_questions_of_a_beginner():
    analysis = run(architecture=STACK + "- Python 3.12\n- PostgreSQL 16\n- Node.js 22\n- Express\n- MQTT\n", testing=TESTS)
    result = plan(
        analysis, tool("PostgreSQL", Kind.SOFTWARE, docs_url="https://www.postgresql.org/docs/"),
        tool("MQTT", Kind.SOFTWARE, docs_url="https://mqtt.org/"), package("express", "Express", NPM), package("pytest", "pytest", PYPI),
    )
    steps = [s for section in result.sections for s in section.steps]
    assert len(steps) > 8
    for step in steps:
        assert step.what and step.why and step.where and step.expect and step.if_it_fails, step.title
        assert bool(step.check) == bool(step.check_expect), step.title
    assert any(s.check == "psql --version" for s in steps)


# Settings


def test_settings_file_has_names_and_no_values():
    analysis = run(architecture=STACK + "- Python 3.12\n- PostgreSQL 16\n- OpenAI API\n")
    result = plan(analysis, tool("PostgreSQL", Kind.SOFTWARE), tool("OpenAI API", Kind.SOFTWARE))
    lines = [line for line in result.files[".env.example"].splitlines() if line and not line.startswith("#")]
    assert lines == ["OPENAI_API_KEY=", "DATABASE_URL="] or lines == ["DATABASE_URL=", "OPENAI_API_KEY="]
    assert any(".gitignore" in c for c in commands(result))


def test_no_settings_no_file():
    assert plan(run(architecture=STACK + "- Express\n"), package("express", "Express", NPM)).files == {}


# MCP servers


def server(packages=(), remotes=()):
    return find_connection({"packages": list(packages), "remotes": list(remotes)}, "Demo Tool")


NPM_SERVER = {"registryType": "npm", "identifier": "@demo/mcp", "version": "1.2.3", "transport": {"type": "stdio"}}
ONLINE = {"type": "streamable-http", "url": "https://mcp.example.com/mcp"}


def test_connection_with_the_least_setup_is_chosen():
    key = {"name": "KEY", "isRequired": True, "isSecret": True}
    assert server([NPM_SERVER], [ONLINE]).url == ONLINE["url"]
    assert server([NPM_SERVER], [{**ONLINE, "headers": [key]}]).command == ["npx", "-y", "@demo/mcp@1.2.3"]
    assert server([{**NPM_SERVER, "registryType": "pypi", "identifier": "demo"}]).command == ["uvx", "demo@1.2.3"]
    assert server([], [{**ONLINE, "headers": [{"name": "KEY", "isSecret": True}]}]).may_need_key


@pytest.mark.parametrize(
    "packages",
    [
        [{**NPM_SERVER, "identifier": "demo; rm -rf /"}],
        [{**NPM_SERVER, "identifier": 'demo" && calc'}],
        [{**NPM_SERVER, "version": "1.0 $(calc)"}],
        [{**NPM_SERVER, "packageArguments": [{"type": "positional", "value": "a`calc`"}]}],
        [{**NPM_SERVER, "packageArguments": [{"type": "positional", "isRequired": True}]}],
        [{**NPM_SERVER, "runtimeArguments": [{"type": "positional", "value": "something"}]}],
        [{**NPM_SERVER, "environmentVariables": [{"name": 'X"; calc', "isRequired": True}]}],
        [{**NPM_SERVER, "registryType": "oci"}],
    ],
)
def test_unclear_or_dangerous_entries_give_no_command(packages):
    assert not server(packages).usable


@pytest.mark.parametrize("url", ['https://a.example/"; calc', "http://a.example/mcp", "https://a.example/$(calc)", "https://a.example/{id}/mcp", "https://a.example/a b"])
def test_unsafe_addresses_give_no_command(url):
    assert not server([], [{**ONLINE, "url": url}]).usable


ASK = STACK + "- Playwright\n## Tooling requirements\n- Browser automation for checking pages\n"


def test_each_assistant_gets_its_own_commands():
    result = plan(run(context=ASK), helper("Playwright", connection=server([NPM_SERVER])))
    found = commands(result)
    assert 'claude mcp add --transport stdio playwright "--" npx -y "@demo/mcp@1.2.3"' in found
    assert 'codex mcp add playwright "--" npx -y "@demo/mcp@1.2.3"' in found
    only = plan(run(context=ASK), helper("Playwright", connection=server([NPM_SERVER])), assistants=[Assistant.CODEX])
    assert not any(c.startswith("claude") for c in commands(only))


def test_online_server_is_followed_by_the_sign_in():
    found = commands(plan(run(context=ASK), helper("Playwright", connection=server([], [ONLINE]))))
    assert "claude mcp add --transport http playwright https://mcp.example.com/mcp" in found and "/mcp" in found
    assert "codex mcp add playwright --url https://mcp.example.com/mcp" in found and "codex mcp login playwright" in found


@pytest.mark.parametrize("online", [True, False])
def test_private_values_are_named_but_never_part_of_a_command_or_file(online):
    key = {"name": "Authorization" if online else "DEMO_KEY", "isRequired": True, "isSecret": True, "description": "A key"}
    connection = server([], [{**ONLINE, "headers": [key]}]) if online else server([{**NPM_SERVER, "environmentVariables": [key]}])
    result = plan(run(context=ASK), helper("Playwright", connection=connection))
    name = "DEMO_TOOL_AUTHORIZATION" if online else "DEMO_KEY"
    claude = json.loads(result.files[".mcp.json"])["mcpServers"]["playwright"]
    codex = tomllib.loads(result.files[".codex/config.toml"])["mcp_servers"]["playwright"]
    if online:
        assert claude["headers"] == {"Authorization": f"${{{name}}}"} and codex["env_http_headers"] == {"Authorization": name}
    else:
        assert claude["env"] == {name: f"${{{name}}}"} and codex["env_vars"] == [name]
        assert claude["args"] == codex["args"] == ["-y", "@demo/mcp@1.2.3"]
    assert any("Read-Host" in c and name in c for c in commands(result))
    assert not any("mcp add" in c for c in commands(result))


def test_server_without_a_clear_start_points_to_its_maker():
    result = plan(run(context=ASK), helper("Playwright", connection=server(), repo_url="https://github.com/demo/mcp"))
    steps = [s for x in result.sections if x.key == "claude" for s in x.steps]
    assert steps[0].where == Where.BROWSER and steps[0].commands == [] and steps[0].links == ["https://github.com/demo/mcp"]


def test_a_skill_that_comes_in_a_bundle_says_so():
    skill = helper("Playwright", Kind.CLAUDE_SKILL, identifier="webapp-testing", install_from="examples@market", comes_with=11)
    result = plan(run(context=ASK), skill, assistants=[Assistant.CLAUDE])
    step = next(s for x in result.sections if x.key == "claude" for s in x.steps)
    assert step.commands == ["/plugin marketplace add anthropics/skills", "/plugin install examples@market"]
    assert "11 other skills" in step.what


# Registries


def test_past_versions_skip_test_and_withdrawn_versions(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    versions = {
        "3.2.0": {"engines": {"node": ">=18"}}, "3.10.0": {"engines": {"node": ">=18"}}, "4.0.0": {"engines": {"node": ">=22"}},
        "5.0.0-beta.1": {"engines": {"node": ">=18"}}, "3.11.0": {"engines": {"node": ">=18"}, "deprecated": "broken"},
    }
    web = Web(httpx2.MockTransport(lambda r: httpx2.Response(200, json={"versions": versions})))
    found = registries.past_npm_versions(web, "demo")
    assert [(p.version, p.runs_on) for p in found] == [("4.0.0", "Node.js >=22"), ("3.10.0", "Node.js >=18")]


# In the app


def test_setup_page_choices_and_downloads(client, project):  # noqa: F811
    assert "Find tools first" in client.get(f"{project}/setup").text
    assert client.get(f"{project}/setup/guide").status_code == 404
    _store(project, package("express", "Express", NPM), package("mqtt", "MQTT", NPM), tool("MQTT", Kind.SOFTWARE, docs_url="https://mqtt.org/"))
    page = client.get(f"{project}/setup").text
    assert "Decide this first" in page and "npm install" in page and "MQTT_URL" in client.get(f"{project}/setup/files/0").text
    assert client.get(f"{project}/setup/files/9").status_code == 404

    client.post(f"{project}/setup", data={"system": "Mac or Linux", "tool": []})
    assert "cp .env.example .env" in client.get(f"{project}/setup").text
    assert client.post(f"{project}/setup", data={"system": "Amiga"}).status_code == 422
    guide = client.get(f"{project}/setup/guide")
    assert "SETUP_GUIDE.md" in guide.headers["content-disposition"] and "#### Step 1:" in guide.text
    assert "#### Step 1:" in client.get(f"{project}/report").text


def test_copy_buttons_point_to_existing_text(client, project):  # noqa: F811
    _store(project, package("express", "Express", NPM))
    page = client.get(f"{project}/setup").text
    targets, ids = re.findall(r'data-copy="([^"]+)"', page), re.findall(r'<pre id="([^"]+)"', page)
    assert targets == ids and len(ids) == len(set(ids)) > 3
