"""Checks every entry of sources.json against the live sites: python -m app.discovery.check_sources

Run it after changing sources.json. Exit code 1 means that something no longer exists.
"""

import sys
from concurrent.futures import ThreadPoolExecutor

from app.analysis.technology_extractor import catalogue
from app.discovery import registries
from app.discovery.web import Reply, Web
from app.models.discovery import Check


def main() -> int:
    web = Web()
    sources = registries.sources()
    known = {entry.name for entry, _ in catalogue()}
    jobs: dict[str, tuple] = {}
    for name, s in sources.items():
        jobs[f"{name}: docs {s.docs}"] = (web.page, s.docs)
        for registry, package in [("pypi", s.pypi), ("npm", s.npm), *((s.driver or {}).items())]:
            if package:
                jobs[f"{name}: {registry} {package}"] = (web.json, registries.package_url(registry, package))
        if s.repo:
            jobs[f"{name}: repository {s.repo}"] = (web.page, f"https://github.com/{s.repo}")
        for package in [*([s.starter.package] if s.starter else []), *s.also]:
            jobs[f"{name}: npm {package}"] = (web.json, registries.package_url("npm", package))
        for server in s.mcp:
            jobs[f"{name}: MCP {server}"] = (web.json, registries.mcp_url(server))
    with ThreadPoolExecutor(12) as pool:
        replies = dict(zip(jobs, pool.map(lambda job: job[0](job[1]), jobs.values()), strict=True))
    plugins, claude, codex = registries.plugins(web), registries.claude_skills(web), registries.codex_skills(web)
    failed = [f"{name}: not in technologies.json" for name in sources if name not in known]
    for name, s in sources.items():
        for wanted, found, label in [(s.plugin, plugins, "plugin"), (s.claude_skill, claude, "Claude skill"), (s.codex_skill, codex, "Codex skill")]:
            if wanted and found.data is not None and wanted not in found.data:
                failed.append(f"{name}: {label} {wanted} does not exist")
    failed += [k for k, r in replies.items() if r.result == Check.FAILED]
    for name, s in sources.items():
        for registry, package in [("pypi", s.pypi), ("npm", s.npm)]:
            if package and s.repo and not isinstance(found := registries.package(web, registry, package, name, s, []), Reply):
                if not found.verified:
                    print(f"NOTE     {name}: {registry} {package} links to {found.repo_url or 'no repository'}, not {s.repo}")
    unknown = [f"{k} ({r.detail})" for k, r in replies.items() if r.result == Check.UNKNOWN]
    print(f"{len(jobs)} entries checked, {len(failed)} failed, {len(unknown)} could not be checked")
    print(*(f"FAILED   {f}" for f in failed), *(f"UNKNOWN  {u}" for u in unknown), sep="\n")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
