"""What each public registry says about a package, MCP server, plugin or skill."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from pydantic import BaseModel, Field

from app.analysis.text import shorten
from app.discovery.web import Reply, Web
from app.models.discovery import Candidate, Check, Connection, Evidence, Kind, PastVersion, Setting

CLAUDE_MCP_DOCS = "https://code.claude.com/docs/en/mcp"
CODEX_MCP_DOCS = "https://learn.chatgpt.com/docs/extend/mcp"
CLAUDE_SKILL_DOCS = "https://code.claude.com/docs/en/skills"
CODEX_SKILL_DOCS = "https://learn.chatgpt.com/docs/build-skills"
PLUGIN_REPO = "https://github.com/anthropics/claude-plugins-official"
_PLUGIN_LIST = "https://raw.githubusercontent.com/anthropics/claude-plugins-official/main/.claude-plugin/marketplace.json"
_CLAUDE_SKILL_LIST = "https://api.github.com/repos/anthropics/skills/contents/skills"
_CODEX_SKILL_LIST = "https://api.github.com/repos/openai/skills/contents/skills/.curated"
_RUNNERS = {"npm": "Node.js", "pypi": "Python", "oci": "Docker", "nuget": ".NET", "mcpb": "a ready-made bundle"}
REGISTRY_NAMES = {"pypi": "PyPI (Python packages)", "npm": "npm (JavaScript packages)"}


class Starter(BaseModel):
    """A command that creates a new project with everything in place."""

    package: str
    command: str


class Source(BaseModel):
    """One entry of sources.json: where a technology officially lives."""

    docs: str
    repo: str = ""
    pypi: str = ""
    npm: str = ""
    driver: dict[str, str] = Field(default_factory=dict)
    """Packages that let a program talk to this technology, by registry."""
    mcp: list[str] = Field(default_factory=list)
    """Only servers in a namespace that the maker of the technology owns. The registry checks
    ownership of namespaces, but anyone may publish a server with "stripe" in its name."""
    plugin: str = ""
    claude_skill: str = ""
    codex_skill: str = ""
    starter: Starter | None = None
    also: list[str] = Field(default_factory=list)
    """npm packages that must be installed together with this one."""
    extra: str = ""
    """Optional part of the Python driver that makes it work without other software."""
    check: str = ""
    """Command that shows whether it is installed."""
    settings: list[Setting] = Field(default_factory=list)


@lru_cache
def sources() -> dict[str, Source]:
    raw = json.loads((Path(__file__).parent / "sources.json").read_text(encoding="utf-8"))
    return {name: Source(**entry) for name, entry in raw.items()}


def package_url(registry: str, package: str) -> str:
    if registry == "pypi":
        return f"https://pypi.org/pypi/{quote(package)}/json"
    # The full record of a popular package can exceed 20 MB, so only the newest version is read.
    return f"https://registry.npmjs.org/{quote(package, safe='@')}/latest"


def _npm_date(web: Web, package: str) -> str:
    """The newest version's date, which the small record leaves out."""
    reply = web.json(f"https://registry.npmjs.org/-/v1/search?size=5&text={quote(package, safe='')}")
    found = (reply.data or {}).get("objects") or []
    return next((str(o["package"].get("date") or "")[:10] for o in found if o["package"].get("name") == package), "")


def package_page(registry: str, package: str) -> str:
    return f"https://pypi.org/project/{package}/" if registry == "pypi" else f"https://www.npmjs.com/package/{package}"


def mcp_url(name: str) -> str:
    return f"https://registry.modelcontextprotocol.io/v0.1/servers/{quote(name, safe='')}/versions/latest"


def _web_link(value: Any) -> str:
    """Links written by publishers are shown, so only plain https links are allowed."""
    text = re.sub(r"^git\+|\.git$", "", str(value or "").strip()).replace("git://", "https://")
    return text if re.fullmatch(r"https://[\w.-]+(?::\d+)?(?:/[^\s\"'<>]*)?", text) else ""


def _site(url: str) -> str:
    host = urlsplit(url).hostname or ""
    site = ".".join(host.split(".")[-2:])
    return "" if site in ("github.com", "readthedocs.io", "github.io") else site


def _is_official(links: list[str], source: Source) -> bool:
    """The package links to the official source code or to the official website."""
    repo = f"github.com/{source.repo}".lower()
    return any(repo in link.lower() or (_site(link) and _site(link) == _site(source.docs)) for link in links)


def _newest_per_runtime(found: list[tuple[str, str]]) -> list[PastVersion]:
    """found is a list of (version, needed runtime). Test versions such as 5.0.0-beta.1 are left out."""
    newest: dict[str, tuple[tuple[int, ...], str]] = {}
    for version, runs_on in found:
        if re.fullmatch(r"\d+(?:\.\d+)*", version):
            order = tuple(map(int, version.split(".")))
            if runs_on not in newest or order > newest[runs_on][0]:
                newest[runs_on] = (order, version)
    ranked = sorted(((o, v, r) for r, (o, v) in newest.items()), reverse=True)
    return [PastVersion(version=v, runs_on=r) for _, v, r in ranked[:15]]


def past_npm_versions(web: Web, name: str) -> list[PastVersion]:
    """Reads the record of every version, which is large. Call it only when the newest version does not suit."""
    reply = web.json(f"https://registry.npmjs.org/{quote(name, safe='@')}", accept="application/vnd.npm.install-v1+json")
    versions = (reply.data or {}).get("versions") or {}
    found = []
    for version, info in versions.items():
        engines = info.get("engines")
        node = engines.get("node") if isinstance(engines, dict) else ""
        if not info.get("deprecated"):
            found.append((version, f"Node.js {node}" if node else ""))
    return _newest_per_runtime(found)


def _past_python_versions(releases: dict[str, Any]) -> list[PastVersion]:
    found = []
    for version, files in releases.items():
        files = [f for f in files or [] if not f.get("yanked")]
        if files:
            needed = files[0].get("requires_python")
            found.append((version, f"Python {needed}" if needed else ""))
    return _newest_per_runtime(found)


def package(web: Web, registry: str, name: str, title: str, source: Source, need_ids: list[str]) -> Candidate | Reply:
    """A Reply is returned when the package could not be confirmed."""
    reply = web.json(package_url(registry, name))
    if reply.result != Check.CONFIRMED:
        return reply
    page = package_page(registry, name)
    warnings: list[str] = []
    past: list[PastVersion] = []
    if registry == "pypi":
        past = _past_python_versions(reply.data.get("releases") or {})
        info = reply.data.get("info") or {}
        version, runs_on = info.get("version") or "", info.get("requires_python") or ""
        files = reply.data.get("urls") or [{}]
        updated = (files[0].get("upload_time_iso_8601") or "")[:10]
        license_name = info.get("license_expression") or info.get("license") or ""
        summary, runs_on = info.get("summary") or "", f"Python {runs_on}" if runs_on else ""
        links = [info.get("home_page"), *(info.get("project_urls") or {}).values()]
        if info.get("yanked"):
            warnings.append("The newest version was withdrawn by its publisher.")
        if reply.data.get("vulnerabilities"):
            warnings.append("The newest version has a reported security problem.")
    else:
        info = reply.data
        version, updated = info.get("version") or "", _npm_date(web, name)
        license_name, summary = info.get("license") or "", info.get("description") or ""
        node = (info.get("engines") or {}).get("node") if isinstance(info.get("engines"), dict) else ""
        runs_on = f"Node.js {node}" if node else ""
        repository = info.get("repository")
        links = [repository.get("url") if isinstance(repository, dict) else repository, info.get("homepage")]
        if info.get("deprecated"):
            warnings.append(f"Its publisher marked it as outdated: {shorten(str(info['deprecated']), 200)}")
    links = [link for link in map(_web_link, links) if link]
    evidence = [
        Evidence(claim=f"The package exists. Newest version: {version or 'unknown'}", url=page, result=Check.CONFIRMED)
    ]
    is_driver = source.driver.get(registry) == name
    if source.repo and not is_driver:
        same = _is_official(links, source)
        evidence.append(
            Evidence(
                claim=f"The package links to the official project ({source.repo})",
                url=f"https://github.com/{source.repo}",
                result=Check.CONFIRMED if same else Check.UNKNOWN,
                detail="" if same else "It links to neither the official source code nor the official website",
            )
        )
    repo_url = next((link for link in links if "github.com/" in link or "gitlab.com/" in link), "")
    return Candidate(
        name=title,
        kind=Kind.PACKAGE,
        identifier=name,
        registry=REGISTRY_NAMES[registry],
        summary=shorten(str(summary), 240),
        need_ids=need_ids,
        version=str(version),
        updated=updated,
        license=shorten(str(license_name), 40),
        runs_on=runs_on,
        docs_url=source.docs if not is_driver else page,
        repo_url=repo_url,
        past_versions=past,
        warnings=warnings,
        evidence=evidence,
    )


def software(web: Web, title: str, source: Source, need_ids: list[str]) -> Candidate:
    """Something installed or used outside a package registry. The documentation page is the evidence."""
    page = web.page(source.docs)
    evidence = [Evidence(claim="The official documentation page exists", url=source.docs, result=page.result, detail=page.detail)]
    candidate = Candidate(name=title, kind=Kind.SOFTWARE, need_ids=need_ids, docs_url=source.docs, evidence=evidence)
    if source.repo:
        candidate.repo_url = f"https://github.com/{source.repo}"
        reply = web.json(f"https://api.github.com/repos/{source.repo}")
        evidence.append(
            Evidence(claim="The official source code exists", url=candidate.repo_url, result=reply.result, detail=reply.detail)
        )
        if reply.result == Check.CONFIRMED:
            candidate.updated = (reply.data.get("pushed_at") or "")[:10]
            candidate.license = (reply.data.get("license") or {}).get("spdx_id") or ""
            candidate.summary = shorten(reply.data.get("description") or "", 240)
            if reply.data.get("archived"):
                candidate.warnings.append("The project is archived: its makers no longer work on it.")
    return candidate


_SAFE_PART = re.compile(r"[\w@%+=:,./-]+")
_SAFE_URL = re.compile(r"https://[\w.-]+(?:/[\w./~-]*)?(?:\?[\w=-]*)?")
_SAFE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,80}")


def _fixed_arguments(arguments: list[dict[str, Any]]) -> list[str] | None:
    """Only values that are complete in the registry. None when something would have to be guessed."""
    result: list[str] = []
    for argument in arguments:
        value, name = argument.get("value"), argument.get("name")
        if value is None or argument.get("variables"):
            if argument.get("isRequired"):
                return None
            continue
        result += [name, str(value)] if argument.get("type") == "named" else [str(value)]
    return result if all(part and _SAFE_PART.fullmatch(part) for part in result) else None


def _program(package: dict[str, Any]) -> Connection | None:
    runner = {"npm": ["npx", "-y"], "pypi": ["uvx"]}.get(package.get("registryType") or "")
    name, version = str(package.get("identifier") or ""), str(package.get("version") or "")
    runtime = _fixed_arguments(package.get("runtimeArguments") or [])
    arguments = _fixed_arguments(package.get("packageArguments") or [])
    # Publishers use "runtimeArguments" in different ways, so anything beyond "-y" would be a guess.
    if not runner or runtime is None or arguments is None or set(runtime) - {"-y"}:
        return None
    if (package.get("transport") or {}).get("type") != "stdio" or not re.fullmatch(r"[\w.+-]+", version):
        return None
    if not re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]+", name):
        return None
    variables = package.get("environmentVariables") or []
    needed = [v for v in variables if v.get("isRequired")]
    if any(not _SAFE_NAME.fullmatch(str(v.get("name"))) for v in needed):
        return None
    return Connection(
        command=[*runner, f"{name}@{version}", *arguments],
        environment=[
            Setting(name=v["name"], what=shorten(v.get("description") or "", 200), official=True, secret=bool(v.get("isSecret")))
            for v in needed
        ],
        may_need_key=any(v.get("isSecret") and not v.get("isRequired") for v in variables),
    )


def _online(remote: dict[str, Any], prefix: str) -> Connection | None:
    url = str(remote.get("url") or "")
    if remote.get("type") != "streamable-http" or not _SAFE_URL.fullmatch(url):
        return None
    headers = remote.get("headers") or []
    needed = [h for h in headers if h.get("isRequired")]
    if any(not _SAFE_NAME.fullmatch(str(h.get("name"))) for h in needed):
        return None
    return Connection(
        url=url,
        headers={
            h["name"]: Setting(
                name=re.sub(r"\W", "_", f"{prefix}_{h['name']}").upper(),
                what=shorten(h.get("description") or "", 200), secret=bool(h.get("isSecret")),
            )
            for h in needed
        },
        may_need_key=any(h.get("isSecret") and not h.get("isRequired") for h in headers),
    )


def find_connection(server: dict[str, Any], title: str) -> Connection:
    """The way with the least to set up. The registry's text ends up in commands, so it is checked strictly."""
    ways = [_online(r, title) for r in server.get("remotes") or []]
    ways += [_program(p) for p in server.get("packages") or []]
    usable = [w for w in ways if w]
    return min(usable, key=lambda w: (len(w.settings), not w.url), default=Connection())


def mcp_server(web: Web, name: str, title: str, need_ids: list[str]) -> Candidate | Reply:
    reply = web.json(mcp_url(name))
    if reply.result != Check.CONFIRMED:
        return reply
    server = reply.data.get("server") or {}
    official = (reply.data.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
    if server.get("name") != name:
        return Reply(Check.UNKNOWN, detail="The registry returned a different server")
    status = official.get("status") or "unknown"
    page = mcp_url(name)
    warnings = [] if status == "active" else [f"The registry lists its status as “{status}”."]
    packages, remotes = server.get("packages") or [], server.get("remotes") or []
    kinds = {p.get("registryType") for p in packages}
    transports = {r.get("type") for r in remotes}

    secrets = [v.get("name") for p in packages for v in p.get("environmentVariables") or [] if v.get("isSecret")]
    secrets += [h.get("name") for r in remotes for h in r.get("headers") or [] if h.get("isSecret")]
    sign_in = f"Needs a private value: {', '.join(dict.fromkeys(filter(None, secrets)))}" if secrets else ""
    if not sign_in:
        sign_in = "The registry lists no key. Online servers usually ask you to sign in." if remotes else "The registry lists no key."

    # Compatibility is judged from the connection types that each assistant documents.
    ways = []
    if "streamable-http" in transports:
        ways.append("an online service")
    if any((p.get("transport") or {}).get("type") == "stdio" for p in packages):
        ways.append("a program on your computer")
    fits = f"Should work. It connects as {' or '.join(ways)}, which this assistant documents. Not tried." if ways else "Unknown: no documented connection type found."
    evidence = [
        Evidence(claim="It is listed in the official MCP registry", url=page, result=Check.CONFIRMED, detail=f"Status: {status}"),
        Evidence(
            claim=f"Its publisher owns the name “{name.split('/')[0]}”",
            url="https://modelcontextprotocol.io/registry/authentication",
            result=Check.CONFIRMED,
            detail="The registry checks this before it accepts a server",
        ),
    ]
    remote_only = remotes and not packages
    return Candidate(
        name=f"{title} MCP server",
        kind=Kind.MCP,
        identifier=name,
        registry="Official MCP registry",
        summary=shorten(server.get("description") or "", 240),
        need_ids=need_ids,
        version=server.get("version") or "",
        updated=(official.get("updatedAt") or "")[:10],
        runs_on="Online service" if remote_only else " or ".join(dict.fromkeys(_RUNNERS.get(k, str(k)) for k in sorted(k for k in kinds if k))),
        docs_url=_web_link(server.get("websiteUrl")),
        repo_url=_web_link((server.get("repository") or {}).get("url")),
        claude_code=fits,
        codex=fits,
        sign_in=sign_in,
        connection=find_connection(server, title),
        warnings=warnings,
        evidence=evidence,
    )


def plugins(web: Web) -> Reply:
    reply = web.json(_PLUGIN_LIST)
    if reply.result == Check.CONFIRMED:
        return Reply(reply.result, {p["name"]: p for p in reply.data.get("plugins") or [] if p.get("name")})
    return reply


def _skill_folder(web: Web, url: str) -> Reply:
    reply = web.json(url)
    if reply.result == Check.CONFIRMED:
        return Reply(reply.result, {e["name"]: _web_link(e.get("html_url")) for e in reply.data if e.get("type") == "dir"})
    return reply


def claude_skill_plugins(web: Web) -> dict[str, tuple[str, int]]:
    """Skill name to the plugin that contains it, and the number of other skills in that plugin."""
    reply = web.json("https://raw.githubusercontent.com/anthropics/skills/main/.claude-plugin/marketplace.json")
    market = (reply.data or {}).get("name") or ""
    found: dict[str, tuple[str, int]] = {}
    for entry in (reply.data or {}).get("plugins") or []:
        skills = [str(s).rsplit("/", 1)[-1] for s in entry.get("skills") or []]
        full = f"{entry.get('name')}@{market}"
        if re.fullmatch(r"[\w-]+@[\w-]+", full):
            found |= {s: (full, len(skills) - 1) for s in skills}
    return found


def claude_skills(web: Web) -> Reply:
    return _skill_folder(web, _CLAUDE_SKILL_LIST)


def codex_skills(web: Web) -> Reply:
    return _skill_folder(web, _CODEX_SKILL_LIST)


def plugin(entry: dict[str, Any], title: str, need_ids: list[str]) -> Candidate:
    author = entry.get("author")
    maker = author.get("name") if isinstance(author, dict) else author
    source = entry.get("source")
    repo_url = _web_link(source.get("url")) if isinstance(source, dict) else ""
    return Candidate(
        name=f"{title} plugin",
        kind=Kind.PLUGIN,
        identifier=f"{entry['name']}@claude-plugins-official",
        registry="Anthropic's plugin directory",
        summary=shorten(entry.get("description") or "", 240),
        need_ids=need_ids,
        docs_url=_web_link(entry.get("homepage")),
        repo_url=repo_url,
        sign_in="The directory does not say whether it needs an account.",
        claude_code="Yes: it is made for Claude Code.",
        codex="No: this package is for Claude Code only.",
        evidence=[
            Evidence(
                claim="It is listed in the plugin directory that Anthropic maintains",
                url=PLUGIN_REPO,
                result=Check.CONFIRMED,
                detail=f"Maker: {maker}" if maker else "The directory does not name its maker",
            )
        ],
    )


def skill(kind: Kind, name: str, url: str, title: str, need_ids: list[str]) -> Candidate:
    claude = kind == Kind.CLAUDE_SKILL
    maker = "Anthropic" if claude else "OpenAI"
    return Candidate(
        name=f"{title}: {name} skill",
        kind=kind,
        identifier=name,
        registry=f"{maker}'s skill collection",
        need_ids=need_ids,
        docs_url=CLAUDE_SKILL_DOCS if claude else CODEX_SKILL_DOCS,
        repo_url=url,
        claude_code="Yes: published by Anthropic for Claude." if claude else "Not checked: published for Codex.",
        codex="Not checked: published for Claude." if claude else "Yes: published by OpenAI for Codex.",
        evidence=[Evidence(claim=f"It is in {maker}'s official skill collection", url=url, result=Check.CONFIRMED)],
    )
