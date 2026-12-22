"""Looks at a project folder without running anything in it."""

import hashlib
import json
import os
import re
import shutil
import tomllib
from collections.abc import Iterator
from pathlib import Path

from app import config
from app.models.testing import Inspection, Part, Suite

_SKIP = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__", "dist", "build", "target", "out",
    ".next", ".nuxt", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "coverage", "vendor", "site-packages", ".idea", ".vscode", ".pio",
}
_MAX_FILES = 20_000
_MAX_DEPTH = 8
_PY_TEST = re.compile(r"(?:test_.+|.+_test)\.py$")
_JS_TEST = re.compile(r".+\.(?:test|spec)\.(?:js|cjs|mjs|jsx|ts|cts|mts|tsx)$")
_CODE = {".py", ".js", ".cjs", ".mjs", ".jsx", ".ts", ".cts", ".mts", ".tsx", ".go", ".rs", ".c", ".h", ".cpp", ".hpp", ".java", ".kt", ".cs", ".json", ".toml", ".ini", ".cfg", ".yaml", ".yml", ".html", ".css", ".vue", ".svelte"}
_DANGEROUS = re.compile(
    r"\brm\s+-|\brimraf\b|\bdel\s+/|\brmdir\b|\bformat\s+[a-z]:|\bdrop\s+(?:database|table)|\bgit\s+(?:push|reset|clean)|"
    r"\b(?:npm|yarn|pnpm)\s+publish|\bdeploy\b|\bterraform\s+(?:apply|destroy)|\bkubectl\b|\bcurl\b|\bwget\b|\bshutdown\b",
    re.I,
)


class FolderError(Exception):
    """The folder cannot be used. The message is shown to the user as it is."""


def open_folder(text: str) -> Path:
    if config.HOSTED:
        raise FolderError("This works only in the version on your own computer.")
    text = text.strip().strip("\"'")
    if not text:
        raise FolderError("Enter the full path of your project folder.")
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise FolderError("Enter the full path, for example C:\\Users\\you\\my-project.")
    try:
        path = path.resolve(strict=True)
    except OSError as exc:
        raise FolderError("This folder does not exist. Copy its path from the address bar of File Explorer.") from exc
    if not path.is_dir():
        raise FolderError("This is a file. Enter the folder that contains your project.")
    system = Path(os.environ.get("SystemRoot", "/usr")).resolve()
    if path == Path(path.anchor) or path == Path.home().resolve() or path == system or system in path.parents:
        raise FolderError("This folder is too general. Choose the folder of one project.")
    return path


def project_files(root: Path) -> Iterator[Path]:
    """Files of the project itself, without installed packages and generated folders. Links are not followed."""
    count = 0
    for current, folders, files in os.walk(root, followlinks=False):
        here = Path(current)
        depth = len(here.relative_to(root).parts)
        folders[:] = sorted(f for f in folders if f not in _SKIP and not (here / f).is_symlink()) if depth < _MAX_DEPTH else []
        for name in sorted(files):
            count += 1
            if count > _MAX_FILES:
                return
            yield here / name


def fingerprint(root: Path) -> str:
    """Changes when a code or settings file is added, removed or saved."""
    digest = hashlib.sha256()
    for path in project_files(root):
        if path.suffix.lower() in _CODE:
            try:
                info = path.stat()
            except OSError:
                continue
            digest.update(f"{path.relative_to(root)}|{info.st_size}|{info.st_mtime_ns}\n".encode())
    return digest.hexdigest()[:16]


def _read(path: Path, limit: int = 1_000_000) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")[:limit]
    except OSError:
        return ""


def _python_packages(folder: Path, names: set[str]) -> dict[str, str]:
    lines: list[str] = []
    for name in sorted(names):
        if re.fullmatch(r"requirements.*\.txt", name):
            lines += _read(folder / name).splitlines()
    if "pyproject.toml" in names:
        try:
            data = tomllib.loads(_read(folder / "pyproject.toml"))
        except tomllib.TOMLDecodeError:
            data = {}
        project = data.get("project") or {}
        lines += [str(d) for d in project.get("dependencies") or []]
        for group in [*(project.get("optional-dependencies") or {}).values(), *(data.get("dependency-groups") or {}).values()]:
            lines += [d for d in group if isinstance(d, str)]
        poetry = (data.get("tool") or {}).get("poetry") or {}
        groups = [poetry.get("dependencies"), *(g.get("dependencies") for g in (poetry.get("group") or {}).values())]
        lines += [f"{k} {v if isinstance(v, str) else ''}" for g in groups if g for k, v in g.items() if k != "python"]
    found = {}
    for line in lines:
        match = re.match(r"\s*([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?\s*([^;#]*)", line)
        if match and not line.lstrip().startswith(("#", "-")):
            found[re.sub(r"[-_.]+", "-", match.group(1)).lower()] = match.group(2).strip()
    return found


def _javascript_packages(data: dict[str, object]) -> dict[str, str]:
    found: dict[str, str] = {}
    for key in ("dependencies", "devDependencies"):
        group = data.get(key)
        if isinstance(group, dict):
            found |= {str(k): str(v) for k, v in group.items()}
    return found


def _python_program(folder: Path, root: Path) -> tuple[Path | None, Path | None]:
    """The project's own Python and its folder of installed packages."""
    for base in dict.fromkeys((folder, root)):
        for name in (".venv", "venv", "env"):
            for program, packages in (("Scripts/python.exe", "Lib/site-packages"), ("bin/python", "lib")):
                candidate = base / name / program
                if candidate.is_file():
                    site = base / name / packages
                    if packages == "lib":
                        site = next(site.glob("python3*/site-packages"), site)
                    return candidate, site
    return None, None


def _show(parts: list[str], root: Path) -> str:
    shown = []
    for part in parts:
        if part.startswith(str(root)):
            part = os.path.relpath(part, root)
        shown.append(f'"{part}"' if " " in part else part)
    return " ".join(shown)


class _Inspector:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.files = list(project_files(root))
        self.names: dict[Path, set[str]] = {}
        for path in self.files:
            self.names.setdefault(path.parent, set()).add(path.name)
        self.parts: list[Part] = []
        self.suites: list[Suite] = []
        self.notes: list[str] = []
        self.node = shutil.which("node")

    def _name(self, folder: Path) -> str:
        return folder.relative_to(self.root).as_posix() or "."

    def _below(self, folder: Path, pattern: re.Pattern[str], owners: list[Path]) -> list[Path]:
        """Test files that belong to this folder and not to a more specific one."""
        found = []
        for path in self.files:
            if pattern.match(path.name) and folder in (path.parent, *path.parents):
                owner = max((o for o in owners if o in path.parents), key=lambda o: len(o.parts), default=folder)
                if owner == folder:
                    found.append(path)
        return found

    def _add(self, tool: str, folder: Path, command: list[str], files: int, problem: str = "", warnings: list[str] | None = None) -> None:
        name = self._name(folder)
        self.suites.append(
            Suite(
                key=f"{tool}:{name}", tool=tool, folder=name, command=command, shown=_show(command, folder),
                test_files=files, problem=problem, warnings=warnings or [],
            )
        )

    def python(self) -> None:
        marks = {"pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "pytest.ini", "tox.ini"}
        roots = [f for f, names in self.names.items() if names & marks or any(re.fullmatch(r"requirements.*\.txt", n) for n in names) or any((f / v / "pyvenv.cfg").is_file() for v in (".venv", "venv", "env"))]
        roots = [f for f in roots if not any(o != f and o in f.parents for o in roots)] or ([self.root] if self._below(self.root, _PY_TEST, []) else [])
        for folder in roots:
            packages = _python_packages(folder, self.names.get(folder, set()))
            self.parts.append(Part(folder=self._name(folder), language="Python", packages=packages))
            tests = self._below(folder, _PY_TEST, roots)
            if not tests:
                continue
            program, site = _python_program(folder, self.root)
            warnings = []
            if program is None:
                fallback = shutil.which("python") or shutil.which("python3")
                if fallback is None:
                    self._add("pytest", folder, [], len(tests), "Python was not found on this computer. Install it first.")
                    continue
                program = Path(fallback)
                warnings.append("This project has no .venv folder, so the Python of your computer is used. Packages may be missing.")
            has_pytest = site is not None and (site / "pytest").is_dir()
            wants_pytest = "pytest" in packages or "pytest.ini" in self.names.get(folder, set()) or "conftest.py" in {t.name for t in self.files}
            uses_unittest = all("unittest" in _read(t, 20_000) for t in tests)
            if has_pytest or (site is None and not uses_unittest):
                self._add("pytest", folder, [str(program), "-m", "pytest", "-p", "no:cacheprovider"], len(tests), warnings=warnings)
            elif uses_unittest and not wants_pytest:
                self._add("unittest", folder, [str(program), "-m", "unittest", "discover", "-v"], len(tests), warnings=warnings)
            else:
                shown = os.path.relpath(program, folder)
                self._add("pytest", folder, [str(program), "-m", "pytest"], len(tests), f"pytest is not installed in this project. Run this in the folder {self._name(folder)}: {shown} -m pip install pytest")

    def javascript(self) -> None:
        roots = [f for f, names in self.names.items() if "package.json" in names]
        for folder in roots:
            try:
                data = json.loads(_read(folder / "package.json"))
            except ValueError:
                self.notes.append(f"{self._name(folder)}/package.json is not valid, so its packages could not be read.")
                continue
            if not isinstance(data, dict):
                continue
            packages = _javascript_packages(data)
            self.parts.append(Part(folder=self._name(folder), language="JavaScript", packages=packages))
            tests = self._below(folder, _JS_TEST, roots)
            if self.node is None:
                if tests:
                    self._add("JavaScript tests", folder, [], len(tests), "Node.js was not found on this computer. Install it first.")
                continue
            known = [
                ("Vitest", "vitest", "vitest/vitest.mjs", ["run"]),
                ("Jest", "jest", "jest/bin/jest.js", []),
                ("Playwright", "@playwright/test", "@playwright/test/cli.js", ["test"]),
            ]
            used = [k for k in known if k[1] in packages]
            for tool, package, script, extra in used:
                # Started directly, because npx could download a package that is missing.
                places = [p / "node_modules" / script for p in (folder, *folder.parents) if self.root in (p, *p.parents)]
                program = next((p for p in places if p.is_file()), None)
                problem = "" if program else f"{tool} is listed but not installed. Run “npm install” in the folder {self._name(folder)}."
                if tests or program:
                    self._add(tool, folder, [self.node, str(program or places[0]), *extra], len(tests), problem)
            if used:
                continue
            script = (data.get("scripts") or {}).get("test") if isinstance(data.get("scripts"), dict) else None
            plain = [t for t in tests if t.suffix in (".js", ".cjs", ".mjs") and "node:test" in _read(t, 20_000)]
            if plain:
                self._add("Node.js test runner", folder, [self.node, "--test"], len(plain))
            elif isinstance(script, str) and "no test specified" not in script:
                text = f"{self._name(folder)}/package.json starts its tests with its own command: {script}"
                risk = " It contains something that can delete, upload or change things." if _DANGEROUS.search(script) else ""
                self.notes.append(f"{text}.{risk} The app does not run custom commands. Run it yourself in a terminal if you trust it.")

    def others(self) -> None:
        for folder, names in self.names.items():
            if "go.mod" in names:
                self.parts.append(Part(folder=self._name(folder), language="Go"))
                count = sum(p.name.endswith("_test.go") for p in self.files if folder in p.parents)
                go = shutil.which("go")
                if count:
                    self._add("Go tests", folder, [go or "go", "test", "-json", "./..."], count, "" if go else "Go was not found on this computer. Install it first.")
            if "Cargo.toml" in names and not any("Cargo.toml" in self.names.get(p, set()) for p in folder.parents if self.root in (p, *p.parents)):
                self.parts.append(Part(folder=self._name(folder), language="Rust"))
                cargo = shutil.which("cargo")
                self._add("Rust tests", folder, [cargo or "cargo", "test", "--no-fail-fast"], 0, "" if cargo else "Rust was not found on this computer. Install it first.")
            if "platformio.ini" in names:
                self.parts.append(Part(folder=self._name(folder), language="Firmware (PlatformIO)"))
                self.notes.append(f"{self._name(folder)} contains firmware. Its tests can write to a connected board, so the app does not run them. Run “pio test” yourself.")
            for mark, language in (("pom.xml", "Java"), ("build.gradle", "Java or Kotlin"), ("build.gradle.kts", "Kotlin"), ("CMakeLists.txt", "C or C++"), ("composer.json", "PHP"), ("Gemfile", "Ruby"), ("pubspec.yaml", "Dart")):
                if mark in names and not any(p.language == language for p in self.parts):
                    self.parts.append(Part(folder=self._name(folder), language=language))
                    self.notes.append(f"This looks like a {language} project. The app cannot run its tests yet.")

    def inspect(self) -> Inspection:
        self.python()
        self.javascript()
        self.others()
        if len(self.files) >= _MAX_FILES:
            self.notes.append(f"The folder has more than {_MAX_FILES} files. Only the first ones were looked at.")
        if not self.files:
            self.notes.append("The folder is empty.")
        return Inspection(folder=str(self.root), files=len(self.files), parts=self.parts, suites=self.suites, notes=self.notes)


def inspect(root: Path) -> Inspection:
    return _Inspector(root).inspect()
