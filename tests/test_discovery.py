"""No real website is contacted. For a live check run: python -m app.discovery.check_sources"""

import httpx2
import pytest

from app import config
from app.analysis.technology_extractor import catalogue
from app.discovery import registries
from app.discovery.engine import discover
from app.discovery.needs import find_needs
from app.discovery.web import Web
from app.models.discovery import Check, Kind
from tests.conftest import run
from tests.test_web import project  # noqa: F401  (a fixture)

STACK = "# X\n## Technology stack\n"


def reply(request: httpx2.Request) -> httpx2.Response:
    """A small copy of the registries."""
    host, path = request.url.host, request.url.path
    if host == "registry.npmjs.org":
        if path.startswith("/-/v1/search"):
            return httpx2.Response(200, json={"objects": [{"package": {"name": "stripe", "date": "2026-12-01T00:00:00Z"}}]})
        name = path.strip("/").removesuffix("/latest")
        info = {"name": name, "version": "1.2.3", "description": "A <b>package</b>", "license": "MIT", "engines": {"node": ">=20"}, "homepage": "javascript:alert(1)"}
        if name == "express":
            info |= {"repository": {"url": "git+https://github.com/expressjs/express.git"}, "deprecated": "Use another one"}
        return httpx2.Response(200, json=info)
    if host == "pypi.org":
        return httpx2.Response(404)
    if host == "registry.modelcontextprotocol.io":
        return httpx2.Response(200, json={
            "server": {
                "name": "com.stripe/mcp", "description": "Payments", "version": "2.0",
                "remotes": [{"type": "streamable-http", "url": "https://mcp.stripe.com", "headers": [{"name": "Authorization", "isSecret": True}]}],
            },
            "_meta": {"io.modelcontextprotocol.registry/official": {"status": "active", "updatedAt": "2026-11-05T00:00:00Z"}},
        })
    if host == "raw.githubusercontent.com":
        return httpx2.Response(200, json={"plugins": [{"name": "stripe", "description": "Stripe help", "author": {"name": "Stripe"}, "homepage": "https://stripe.com"}]})
    return httpx2.Response(200, json={})


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    return Web(httpx2.MockTransport(reply))


def names(discovery):
    return {c.identifier or c.name for c in discovery.candidates}


# Needs


def need_options(**documents):
    return [(n.technologies, n.aspect) for n in find_needs(run(**documents))]


def test_no_documents_no_needs():
    assert need_options(architecture="# X\n## Overview\nA paper notebook.\n") == []


def test_tests_without_a_tool_create_one_need_with_alternatives():
    options = need_options(architecture=STACK + "- Node.js 22\n", testing="# T\n## Unit tests\n- Adding numbers gives the sum\n")
    assert (["Vitest", "Jest"], "self") in options


def test_a_named_test_tool_is_enough():
    options = need_options(architecture=STACK + "- Python 3.12\n- pytest\n", testing="# T\n## Unit tests\n- Adding numbers gives the sum\n")
    assert [o for o in options if "pytest" in o[0]] == [(["pytest"], "self"), (["pytest"], "driver"), (["pytest"], "assistant")]


def test_manual_and_hardware_tests_need_no_test_tool():
    options = need_options(architecture=STACK + "- Python 3.12\n", testing="# T\n## Manual checks\n- The colors look right on screen\n")
    assert not any("pytest" in o[0] for o in options)


def test_ruled_out_technology_is_not_looked_up():
    assert not any("MongoDB" in o[0] for o in need_options(architecture=STACK + "- We will not use MongoDB\n"))


def test_context_file_can_ask_for_help():
    options = need_options(context="# X\n## Tooling and integration requirements\n- Browser automation for checking pages\n")
    assert (["Playwright"], "assistant") in options


# Candidates


def test_every_candidate_has_a_need_and_evidence(web):
    d = discover(run(architecture=STACK + "- Node.js with Express\n- Stripe\n"), web)
    ids = {n.id for n in d.needs}
    assert d.candidates and all(c.need_ids and set(c.need_ids) <= ids and c.evidence for c in d.candidates)
    assert [n.id for n in d.needs] == [f"N{i}" for i in range(1, len(d.needs) + 1)]


def test_packages_fit_the_language_of_the_project(web):
    d = discover(run(architecture=STACK + "- Node.js\n- Stripe\n"), web)
    drivers = [c for c in d.candidates if c.kind == Kind.PACKAGE]
    assert [(c.identifier, c.registry, c.updated) for c in drivers] == [("stripe", registries.REGISTRY_NAMES["npm"], "2026-12-01")]


def test_package_facts_warnings_and_unsafe_links(web):
    d = discover(run(architecture=STACK + "- Express\n- NestJS\n"), web)
    express, nest = (next(c for c in d.candidates if c.name == n) for n in ("Express", "NestJS"))
    assert express.verified and express.repo_url == "https://github.com/expressjs/express"
    assert "outdated" in express.warnings[0]
    assert not nest.verified  # it links to neither the official code nor the official website
    assert nest.repo_url == ""


def test_missing_package_is_reported_and_not_offered(web):
    d = discover(run(architecture=STACK + "- Python with Flask\n"), web)
    assert "Flask" not in names(d)
    assert any(x.name == "Flask" and "could not be found" in x.reason for x in d.left_out)


def test_mcp_server_and_plugin(web):
    d = discover(run(architecture=STACK + "- Stripe\n"), web)
    server = next(c for c in d.candidates if c.kind == Kind.MCP)
    assert (server.identifier, server.verified) == ("com.stripe/mcp", True)
    assert "Authorization" in server.sign_in and "Not tried" in server.codex
    plugin = next(c for c in d.candidates if c.kind == Kind.PLUGIN)
    assert plugin.identifier == "stripe@claude-plugins-official" and plugin.codex.startswith("No")


def test_a_different_server_in_the_answer_is_not_trusted(web):
    d = discover(run(architecture=STACK + "- PayPal\n"), web)  # the fake registry answers with Stripe's server
    assert not [c for c in d.candidates if c.kind == Kind.MCP]


def test_unknown_technology_is_named_but_not_sent_anywhere(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    asked = []
    web = Web(httpx2.MockTransport(lambda r: asked.append(str(r.url)) or reply(r)))
    d = discover(run(architecture=STACK + "\n| Layer | Technology |\n|---|---|\n| Storage | SecretInternalTool |\n"), web)
    assert [x.name for x in d.left_out] == ["SecretInternalTool"] and asked == []


def test_everything_survives_without_internet(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)

    def offline(request):
        raise httpx2.ConnectError("offline")

    d = discover(run(architecture=STACK + "- Express\n- PostgreSQL\n- Stripe\n"), Web(httpx2.MockTransport(offline)))
    assert not any(c.verified for c in d.candidates)
    assert any(x.name == "Express" and "could not be checked" in x.reason for x in d.left_out)


def test_replies_are_kept_and_failures_are_not(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    codes = iter([500, 200])
    web = Web(httpx2.MockTransport(lambda r: httpx2.Response(next(codes), json={"a": 1})))
    url = "https://pypi.org/pypi/x/json"
    assert web.json(url).result == Check.UNKNOWN
    assert web.json(url).data == {"a": 1}
    assert web.json(url).data == {"a": 1}  # a third request would fail, because no codes are left


def test_blocked_is_not_the_same_as_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    for code, expected in [(404, Check.FAILED), (403, Check.UNKNOWN), (429, Check.UNKNOWN), (200, Check.CONFIRMED)]:
        assert Web(httpx2.MockTransport(lambda r, c=code: httpx2.Response(c))).page("https://x.example").result == expected


# The curated list


def test_sources_are_well_formed():
    from app.discovery.needs import _CAPABILITIES

    known = {entry.name for entry, _ in catalogue()} | {name for _, name, _ in _CAPABILITIES}
    for name, source in registries.sources().items():
        assert name in known, name
        assert source.docs.startswith("https://"), name
        assert all("/" in server for server in source.mcp), name


# In the app


def test_tools_page(client, project, monkeypatch):  # noqa: F811
    assert "Find tools" in client.get(f"{project}/tools").text
    assert client.get(f"{project}/tools/json").status_code == 404
    monkeypatch.setattr("app.main.Web", lambda: Web(httpx2.MockTransport(reply)))
    assert client.post(f"{project}/tools").json()["redirect"] == f"{project}/tools"
    page = client.get(f"{project}/tools").text
    assert "Add to the project" in page and "Vitest" in page
    assert "Your documents disagree about" in page and "javascript:alert" not in page
    assert "A &lt;b&gt;package" in page
    assert client.get(f"{project}/tools/json").json()["evaluation"]["items"]
    assert "Not known yet." not in client.get(f"{project}/report").text
    assert "You changed the review" not in page


def test_changed_answers_make_the_search_outdated(client, project, monkeypatch):  # noqa: F811
    import os
    import time

    monkeypatch.setattr("app.main.Web", lambda: Web(httpx2.MockTransport(reply)))
    client.post(f"{project}/tools")
    path = config.OUTPUT_DIR / project.rsplit("/", 1)[1] / "discovery.json"
    os.utime(path, (time.time() - 60,) * 2)
    client.post(f"{project}/answers", data={"key": "version:node.js", "answer": "Node.js 22"})
    assert "You changed the review" in client.get(f"{project}/tools").text
