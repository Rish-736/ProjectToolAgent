"""Looks up candidates for each need and collects the evidence. It does not judge or rank them."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from app.analysis.technology_extractor import catalogue
from app.discovery import registries
from app.discovery.needs import find_needs, languages
from app.discovery.web import Reply, Web
from app.evaluation.compatibility import Fit, check_runtime
from app.models.discovery import Candidate, Check, Discovery, Evidence, Kind, LeftOut, Need
from app.models.project import ProjectAnalysis

log = logging.getLogger(__name__)
Job = Callable[[], Candidate | Reply]


def _jobs(web: Web, needs: list[Need], wanted: set[str]) -> tuple[list[tuple[str, str, Job]], list[LeftOut]]:
    known = registries.sources()
    jobs: list[tuple[str, str, Job]] = []
    left_out: list[LeftOut] = []
    claude, codex, plugins = (Reply(Check.UNKNOWN) for _ in range(3))
    helped = [known[name] for n in needs if n.aspect == "assistant" for name in n.technologies if name in known]
    if any(s.claude_skill for s in helped):
        claude = registries.claude_skills(web)
    if any(s.codex_skill for s in helped):
        codex = registries.codex_skills(web)
    if any(s.plugin for s in helped):
        plugins = registries.plugins(web)

    def listed(collection: Reply, name: str, make: Callable[[], Candidate]) -> Job:
        if collection.data is None:
            return lambda: Reply(collection.result, detail=collection.detail or "Its list could not be read")
        return make if name in collection.data else lambda: Reply(Check.FAILED, detail="It is no longer in the list")

    categories = {entry.name: entry.category for entry, _ in catalogue()}
    for need, name in [(n, name) for n in needs for name in n.technologies]:
        ids = [need.id]
        source = known.get(name)
        if source is None:
            if need.aspect == "self":
                if categories.get(name) == "Interface or protocol":
                    left_out.append(LeftOut(name=name, reason="It is a way for systems to exchange data, not something to install."))
                    continue
                left_out.append(LeftOut(name=name, reason="It is not in this app's list of official sources, so it was not looked up. Check it yourself."))
            continue
        if need.aspect == "self":
            packages = {r: getattr(source, r) for r in ("pypi", "npm") if getattr(source, r)}
            # Without a known language, show every version of the package.
            chosen = {r: p for r, p in packages.items() if r in wanted} or packages
            for registry, package in chosen.items():
                jobs.append((name, name, lambda r=registry, p=package, n=name, s=source, i=ids: registries.package(web, r, p, n, s, i)))
            if not packages:
                jobs.append((name, name, lambda n=name, s=source, i=ids: registries.software(web, n, s, i)))
        elif need.aspect == "driver":
            for registry, package in source.driver.items():
                if registry in wanted:
                    title = f"{package} for {name}"
                    jobs.append((title, name, lambda r=registry, p=package, t=title, s=source, i=ids: registries.package(web, r, p, t, s, i)))
        else:
            for server in source.mcp:
                jobs.append((server, name, lambda v=server, n=name, i=ids: registries.mcp_server(web, v, n, i)))
            if source.plugin:
                jobs.append((f"{source.plugin} plugin", name, listed(plugins, source.plugin, lambda s=source, n=name, i=ids: registries.plugin(plugins.data[s.plugin], n, i))))
            for kind, skill, found in ((Kind.CLAUDE_SKILL, source.claude_skill, claude), (Kind.CODEX_SKILL, source.codex_skill, codex)):
                if skill:
                    jobs.append((f"{skill} skill", name, listed(found, skill, lambda k=kind, w=skill, f=found, n=name, i=ids: registries.skill(k, w, f.data[w], n, i))))
    return jobs, left_out


def discover(analysis: ProjectAnalysis, web: Web) -> Discovery:
    needs = find_needs(analysis)
    wanted = languages([t for t in analysis.technologies if not t.ruled_out])
    jobs, left_out = _jobs(web, needs, wanted)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda job: job[2](), jobs))

    candidates: dict[tuple[Kind, str], Candidate] = {}
    for (title, technology, _), result in zip(jobs, results, strict=True):
        if isinstance(result, Reply):
            reason = "It could not be found in its registry." if result.result == Check.FAILED else f"It could not be checked. {result.detail}."
            left_out.append(LeftOut(name=title, reason=reason))
            continue
        result.technology = technology
        key = (result.kind, result.identifier or result.name)
        if key in candidates:  # one tool can answer several needs
            candidates[key].need_ids += [i for i in result.need_ids if i not in candidates[key].need_ids]
        else:
            candidates[key] = result

    if any(c.kind == Kind.MCP for c in candidates.values()):
        pages = {url: web.page(url) for url in (registries.CLAUDE_MCP_DOCS, registries.CODEX_MCP_DOCS)}
        for candidate in candidates.values():
            if candidate.kind == Kind.MCP:
                for url, assistant in ((registries.CLAUDE_MCP_DOCS, "Claude Code"), (registries.CODEX_MCP_DOCS, "Codex")):
                    candidate.evidence.append(Evidence(claim=f"{assistant} documents how to add MCP servers", url=url, result=pages[url].result, detail=pages[url].detail))

    skill_plugins = registries.claude_skill_plugins(web) if any(c.kind == Kind.CLAUDE_SKILL for c in candidates.values()) else {}
    for candidate in candidates.values():
        if candidate.kind == Kind.CLAUDE_SKILL and candidate.identifier in skill_plugins:
            candidate.install_from, candidate.comes_with = skill_plugins[candidate.identifier]
    unsuited = [c for c in candidates.values() if c.runs_on.startswith("Node.js") and check_runtime(c, analysis)[0] in (Fit.NO, Fit.UNKNOWN)]
    with ThreadPoolExecutor(8) as pool:
        for candidate, past in zip(unsuited, pool.map(lambda c: registries.past_npm_versions(web, c.identifier), unsuited), strict=True):
            candidate.past_versions = past

    answered = {i for c in candidates.values() for i in c.need_ids}
    kept = [n for n in needs if n.id in answered]
    numbers = {need.id: f"N{i}" for i, need in enumerate(kept, 1)}
    for need in kept:
        need.id = numbers[need.id]
    for candidate in candidates.values():
        candidate.need_ids = [numbers[i] for i in candidate.need_ids]
    log.info("Tool discovery: %s needs, %s candidates, %s left out", len(kept), len(candidates), len(left_out))
    return Discovery(created=datetime.now(UTC), needs=kept, candidates=list(candidates.values()), left_out=left_out)
