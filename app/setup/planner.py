"""Turns the chosen tools into instructions for someone who has never done this before.

Every step says what it does, why, where to run it, what to expect, how to check it and what to do if
it fails. Commands contain only names that were checked in their registry. No step contains a private
key or asks the user to type one into a command, because terminals remember commands.
"""

import json
import re
from collections.abc import Callable

from app.discovery import registries
from app.discovery.needs import JS_SERVERS
from app.evaluation.compatibility import suitable_version
from app.models.discovery import Candidate, Connection, Kind, Setting
from app.models.project import ProjectAnalysis
from app.models.recommendation import Assistant, Evaluation, Recommendation, Verdict
from app.models.setup import PlannedSetting, Section, SetupPlan, Step, System, Where

_FOR_DEVELOPERS = {"Testing", "Build and delivery", "Programming language"}
_WEB_PAGES = {"Frontend framework", "Styling", "Web framework"}
_IN_STARTER = {"Vite", "React", "Vue", "Svelte", "TypeScript", "Next.js", "Angular", "NestJS", "Nuxt"}
_PIP_HELP = "Read the last lines of the message. “No matching distribution” usually means that the Python version is too old or too new. “Could not connect” means an internet problem."
_NPM_HELP = "Read the lines that start with “npm error”. “ERESOLVE” means that two packages need different versions of a third one. “ENOTFOUND” means an internet problem."


def selection_key(candidate: Candidate) -> str:
    return f"{candidate.kind}:{candidate.identifier or candidate.name}"


def is_selected(item: Recommendation, choices: dict[str, bool]) -> bool:
    """Recommended tools are included and optional ones are not, until the user decides otherwise."""
    good = item.verdict in (Verdict.ESSENTIAL, Verdict.RECOMMENDED)
    if item.planned:
        return good
    return choices.get(selection_key(item.candidate), good) and item.verdict not in (Verdict.REJECTED, Verdict.WAITING)


def _q(text: str) -> str:
    """Quotes keep PowerShell from giving @, * and similar characters a meaning of its own."""
    return text if re.fullmatch(r"[\w./:=+-]+", text) and text != "--" else f'"{text}"'


def _names(items: list[Recommendation]) -> str:
    return ", ".join(dict.fromkeys(i.candidate.technology for i in items))


class _Planner:
    def __init__(self, analysis: ProjectAnalysis, evaluation: Evaluation, choices: dict[str, bool], system: System) -> None:
        self.analysis = analysis
        self.windows = system == System.WINDOWS
        self.system = system
        self.assistants = evaluation.assistants
        self.sources = registries.sources()
        self.technologies = {t.name: t for t in analysis.technologies}
        self.items = [i for i in evaluation.items if is_selected(i, choices)]
        self.waiting = evaluation.pick(Verdict.WAITING)
        self.python = r".venv\Scripts\python" if self.windows else ".venv/bin/python"
        self.system_python = "python" if self.windows else "python3"
        self.files: dict[str, str] = {}
        self.values: list[PlannedSetting] = []

    # Small helpers

    def _category(self, item: Recommendation) -> str:
        technology = self.technologies.get(item.candidate.technology)
        return technology.category if technology else "Testing"  # only test tools are added by the app itself

    def _packages(self, registry: str) -> list[Recommendation]:
        return [
            i for i in self.items
            if i.candidate.kind == Kind.PACKAGE and i.candidate.registry == registries.REGISTRY_NAMES[registry] and not i.installed
        ]

    def _version(self, item: Recommendation) -> tuple[str, bool]:
        """The version to install, and whether the documents asked for it."""
        technology = self.technologies.get(item.candidate.technology)
        is_driver = any(n.aspect == "driver" for n in item.needs)
        if technology and technology.version and not is_driver:
            return technology.version, True
        return suitable_version(item.candidate, self.analysis) or item.candidate.version, False

    def _npm_names(self, items: list[Recommendation]) -> list[str]:
        names = []
        for item in items:
            version, _ = self._version(item)
            for name in [item.candidate.identifier, *self.sources[item.candidate.technology].also]:
                # Companion packages follow their own numbering, except react-dom, which always matches React.
                same = name in (item.candidate.identifier, "react-dom")
                names.append(_q(f"{name}@{version}" if same else name))
        return names

    def _pip_names(self, items: list[Recommendation]) -> list[str]:
        names = []
        for item in items:
            version, documented = self._version(item)
            source = self.sources[item.candidate.technology]
            name = item.candidate.identifier + (f"[{source.extra}]" if source.extra else "")
            loose = documented and version.count(".") < 2
            names.append(_q(f"{name}=={version}{'.*' if loose else ''}"))
        return names

    # Sections

    def preparation(self) -> Section:
        steps = [
            Step(
                title="Open a terminal in your project folder",
                what="A terminal is a window where you type commands. " + (
                    "Open your project folder in File Explorer, click the address bar, type powershell and press Enter. If you have no folder yet, create an empty one first."
                    if self.windows else "Open the Terminal app, type cd and a space, drag your project folder into the window and press Enter. If you have no folder yet, create an empty one first."
                ),
                why="Commands act on the folder that the terminal is in.",
                where=Where.PROJECT,
                expect="A line that contains the name of your project folder.",
                if_it_fails="Type cd and a space, then the full path of the folder in quotation marks, and press Enter.",
            )
        ]
        for runtime, registry in (("Node.js", "npm"), ("Python", "pypi")):
            technology = self.technologies.get(runtime)
            used = technology and not technology.ruled_out
            helpers = any(self._connection(i).command[:1] == ["npx"] for i in self.items) if runtime == "Node.js" else False
            if not (self._packages(registry) or used or helpers):
                continue
            version = technology.version if technology and used else ""
            command = "node --version" if runtime == "Node.js" else f"{self.system_python} --version"
            page = "https://nodejs.org/en/download" if runtime == "Node.js" else "https://www.python.org/downloads/"
            wanted = f"version {version}" if version else "a recent version"
            steps.append(
                Step(
                    title=f"Check {runtime}",
                    what=f"{runtime} runs {'JavaScript' if runtime == 'Node.js' else 'Python'} programs on your computer.",
                    why=f"Your project or its tools need {wanted}.",
                    where=Where.TERMINAL,
                    commands=[command],
                    links=[page],
                    expect=f"A version number{f' that starts with {version}' if version else ''}.",
                    if_it_fails=f"If the command is not found or shows another version, install {runtime} from the link. Then close the terminal, open it again and repeat this step."
                    + (" During the Python installation, tick “Add python.exe to PATH”." if runtime == "Python" and self.windows else ""),
                )
            )
        if any(self._connection(i).command[:1] == ["uvx"] for i in self.items):
            page = "https://docs.astral.sh/uv/getting-started/installation/"
            steps.append(
                Step(
                    title="Check uv",
                    what="uv is a program that starts tools written in Python.",
                    why="One of the MCP servers below is started with it.",
                    where=Where.TERMINAL,
                    commands=["uvx --version"],
                    links=[page],
                    expect="A version number.",
                    if_it_fails="If the command is not found, install uv from the link. Then open the terminal again and repeat this step.",
                )
            )
        for item in self.items:
            candidate, name = item.candidate, item.candidate.technology
            source = self.sources.get(name)
            if candidate.kind != Kind.SOFTWARE or name in ("Node.js", "Python") or item.installed or not source or not source.check:
                continue
            version = self.technologies[name].version if name in self.technologies else ""
            steps.append(
                Step(
                    title=f"Install {name}",
                    what=f"{name} is a separate program. It is not part of your project's packages.",
                    why=item.why,
                    where=Where.BROWSER,
                    links=[source.docs],
                    expect=f"The website offers an installer or instructions for {self.system}." + (f" Choose version {version}." if version else ""),
                    check=source.check,
                    check_where=Where.TERMINAL,
                    check_expect="A version number.",
                    if_it_fails=f"Close the terminal, open it again and repeat the check. If {name} runs on another computer or in the cloud, you do not need it here.",
                )
            )
        return Section(
            key="prepare", title="Get your computer ready",
            intro="These programs are installed once for the whole computer.", steps=steps,
        )

    def others(self) -> Section | None:
        """Hardware, services and languages without a check: one step with links instead of one each."""
        items = [
            i for i in self.items
            if i.candidate.kind == Kind.SOFTWARE and i.candidate.technology not in ("Node.js", "Python")
            and not self.sources[i.candidate.technology].check and not i.installed
        ]
        if not items:
            return None
        step = Step(
            title=f"Read the start pages of {_names(items)}",
            what="These are services, hardware, languages or standards. Each has its own way to start, so this app gives you the official page and no command.",
            why="Your documents chose them.",
            where=Where.BROWSER,
            links=[i.candidate.docs_url for i in items],
            expect="You know which account, device or program each one needs.",
            if_it_fails="Search the official page for “getting started” or “installation”.",
        )
        return Section(key="others", title="Services, hardware and other parts", intro="Set these up when you reach the part of the project that uses them.", steps=[step])

    def python_packages(self) -> Section | None:
        items = self._packages("pypi")
        if not items:
            return None
        tools = [i for i in items if self._category(i) in _FOR_DEVELOPERS]
        main = [i for i in items if i not in tools]
        steps = [
            Step(
                title="Create a private Python environment",
                what="This creates a folder called .venv that holds the Python packages of this project only.",
                why="Projects often need different versions of the same package. This keeps them apart.",
                where=Where.PROJECT,
                commands=[f"{self.system_python} -m venv .venv"],
                expect="No message. After a few seconds there is a new folder called .venv.",
                check=f"{self.python} --version",
                check_where=Where.PROJECT,
                check_expect="A Python version number.",
                if_it_fails="Check that the earlier step “Check Python” worked, and that you are in the project folder.",
                skip_when="your project already has a .venv folder",
            )
        ]
        for group, label in ((main, "packages the project uses"), (tools, "tools for building and testing")):
            if group:
                steps.append(self._python_step(group, label))
        if any(i.candidate.technology == "Playwright" for i in items):
            steps.append(self._playwright(f"{self.python} -m playwright install"))
        return Section(key="python", title="Python packages", intro="A package is a reusable piece of software that your project's code uses.", steps=steps)

    def _python_step(self, items: list[Recommendation], label: str) -> Step:
        names = " ".join(i.candidate.identifier for i in items)
        return Step(
            title=f"Install the Python {label}",
            what=f"Installs {_names(items)}." + self._older(items),
            why=" ".join(dict.fromkeys(i.why for i in items)),
            where=Where.PROJECT,
            commands=[f"{self.python} -m pip install {' '.join(self._pip_names(items))}"],
            expect="Many lines, and near the end “Successfully installed” or “already satisfied”.",
            check=f"{self.python} -m pip show {names}",
            check_where=Where.PROJECT,
            check_expect="The name and version of each package.",
            if_it_fails=_PIP_HELP,
        )

    def _older(self, items: list[Recommendation]) -> str:
        notes = []
        for item in items:
            version, documented = self._version(item)
            if documented:
                notes.append(f"{item.candidate.technology} {version} is the version in your documents.")
            elif version != item.candidate.version:
                notes.append(f"{item.candidate.identifier} {version} is not the newest version, but the newest one does not run on your version of {item.candidate.runs_on.split(' ')[0]}.")
        return "".join(f" {n}" for n in notes)

    def _playwright(self, command: str) -> Step:
        return Step(
            title="Download the test browsers",
            what="Playwright uses its own copies of the browsers. This downloads them. They take several hundred megabytes.",
            why="Without them, browser tests cannot start.",
            where=Where.PROJECT,
            commands=[command],
            expect="Progress bars for Chromium, Firefox and WebKit.",
            if_it_fails="Check your internet connection and the free space on your disk, then run the command again.",
        )

    def javascript_packages(self) -> Section | None:
        items = self._packages("npm")
        if not items:
            return None
        steps: list[Step] = []
        names = {i.candidate.technology for i in items}
        starter = next((n for n in ("Next.js", "Nuxt", "Angular", "NestJS", "Vite") if n in names), None)
        covered: list[Recommendation] = []
        if starter and self.sources[starter].starter:
            covered = [i for i in items if i.candidate.technology in _IN_STARTER and (starter != "NestJS" or i.candidate.technology in ("NestJS", "TypeScript"))]
            also = [n for n in ("React", "Vue", "Svelte", "TypeScript") if n in names and n != starter]
            asked = [f"{i.candidate.technology} {self._version(i)[0]}" for i in covered if self._version(i)[1]]
            steps.append(
                Step(
                    title=f"Create the {'server' if starter == 'NestJS' else 'website'} part with {starter}",
                    what=f"This official command creates a new folder with a working start for {' and '.join([starter, *also])}."
                    + (f" It uses the newest versions. Your documents ask for {', '.join(asked)}, so compare them afterwards." if asked else ""),
                    why="These packages need several files that fit together. The command creates them for you.",
                    where=Where.PROJECT,
                    commands=[self.sources[starter].starter.command],
                    links=[self.sources[starter].docs],
                    expect="A few questions, such as a name for the folder." + (f" When asked, choose {' and '.join(also)}." if also else "") + " At the end it shows which commands to run next.",
                    if_it_fails="If it says that the folder is not empty, choose another folder name. Otherwise follow the official page.",
                    skip_when="your project already has this part",
                )
            )
        rest = [i for i in items if i not in covered]
        pages = [i for i in rest if self._category(i) in _WEB_PAGES]
        tools = [i for i in rest if self._category(i) in _FOR_DEVELOPERS]
        server = [i for i in rest if i not in pages and i not in tools]
        separate = bool(covered or pages) and bool({i.candidate.technology for i in server} & JS_SERVERS)
        if rest:
            steps.append(
                Step(
                    title="Create package.json",
                    what="package.json is the file that lists the JavaScript packages of your project.",
                    why="The commands below add their packages to this list, so others can install the same ones.",
                    where=Where.PROJECT,
                    commands=["npm init -y"],
                    expect="The content of the new file.",
                    if_it_fails=_NPM_HELP,
                    skip_when="the folder already has a package.json",
                )
            )
        for group, label, option in ((server, "packages the project uses", ""), (pages, "packages for the web pages", ""), (tools, "tools for building and testing", "--save-dev ")):
            if group:
                place = ""
                if separate:
                    place = " If the website and the server have separate folders, run this in the folder of the " + {id(server): "server", id(pages): "website"}.get(id(group), "part that is tested") + "."
                steps.append(
                    Step(
                        title=f"Install the JavaScript {label}",
                        what=f"Installs {_names(group)}.{self._older(group)}{place}",
                        why=" ".join(dict.fromkeys(i.why for i in group)),
                        where=Where.PROJECT,
                        commands=[f"npm install {option}{' '.join(self._npm_names(group))}"],
                        expect="“added … packages”. Lines with “warn” are usually harmless.",
                        check="npm ls --depth=0",
                        check_where=Where.PROJECT,
                        check_expect=f"A list that contains {', '.join(i.candidate.identifier for i in group)}.",
                        if_it_fails=_NPM_HELP,
                    )
                )
        if any(i.candidate.technology == "Playwright" for i in items):
            steps.append(self._playwright("npx playwright install"))
        return Section(key="javascript", title="JavaScript packages", intro="A package is a reusable piece of software that your project's code uses.", steps=steps)

    def settings(self) -> Section | None:
        found: dict[str, tuple[Setting, list[str]]] = {}
        for item in self.items:
            if item.candidate.kind in (Kind.PACKAGE, Kind.SOFTWARE):
                for setting in self.sources[item.candidate.technology].settings:
                    users = found.setdefault(setting.name, (setting, []))[1]
                    if item.candidate.technology not in users:
                        users.append(item.candidate.technology)
        if not found:
            return None
        lines = [
            "# Settings of the project. Copy this file, name the copy .env and fill in the values there.",
            "# Never put real values in this file, and never upload the file .env anywhere.",
        ]
        for name, (setting, users) in found.items():
            note = "Read automatically by the official library." if setting.official else "This name is a suggestion. Your code decides which name it reads."
            self.values.append(PlannedSetting(name=name, what=setting.what, used_by=", ".join(users), place="The file .env in your project"))
            lines += ["", f"# {', '.join(users)}: {setting.what}. {note}", f"{name}="]
        self.files[".env.example"] = "\n".join(lines) + "\n"
        copy = "Copy-Item .env.example .env" if self.windows else "cp .env.example .env"
        ignore = 'Add-Content -Encoding utf8 .gitignore ".env"' if self.windows else 'echo ".env" >> .gitignore'
        steps = [
            Step(
                title="Create the settings file",
                what="An environment variable is a setting that is stored outside your code. The file .env holds them. First put the downloaded .env.example into your project folder.",
                why=f"Your project needs {len(found)} setting{'s' if len(found) != 1 else ''}: {', '.join(found)}.",
                where=Where.PROJECT,
                commands=[copy],
                expect="No message. There is a new file called .env. Open it in a text editor and fill in the values.",
                if_it_fails="If the file is not found, check that .env.example is in the project folder and that your browser kept its exact name.",
                skip_when="your project already has a .env file. Add the missing lines by hand instead",
            ),
            Step(
                title="Keep the settings private",
                what="This adds .env to .gitignore, the list of files that Git never uploads.",
                why="Anyone who sees a private key can use your account.",
                where=Where.PROJECT,
                commands=[ignore],
                expect="No message.",
                check="git check-ignore .env",
                check_where=Where.PROJECT,
                check_expect="The answer “.env”. An error about “not a git repository” only means that you do not use Git here yet.",
                if_it_fails="Open .gitignore in a text editor and add a line with .env.",
            ),
        ]
        return Section(key="settings", title="Settings and keys", intro="An API key is a private credential that lets your project use a service on your account.", steps=steps)

    # AI coding assistants

    @staticmethod
    def _connection(item: Recommendation) -> Connection:
        return item.candidate.connection or Connection()

    @staticmethod
    def _slug(candidate: Candidate) -> str:
        return re.sub(r"[^a-z0-9]+", "-", candidate.technology.lower()).strip("-")

    def assistant(self, name: Assistant) -> Section | None:
        items = [i for i in self.items if i.for_assistant and name in (i.assistants or [])]
        if name not in self.assistants or not items:
            return None
        claude = name == Assistant.CLAUDE
        steps: list[Step] = []
        entries: list[tuple[str, Connection]] = []
        for item in items:
            candidate = item.candidate
            if candidate.kind == Kind.MCP:
                connection = self._connection(item)
                if not connection.usable:
                    steps.append(self._by_hand(item, name))
                elif connection.settings:
                    entries.append((self._slug(candidate), connection))
                    steps += self._with_keys(item, connection, claude)
                else:
                    steps += self._simple_server(item, connection, claude)
            elif candidate.kind == Kind.PLUGIN:
                steps.append(self._plugin(item, candidate.identifier, []))
            elif candidate.kind == Kind.CLAUDE_SKILL:
                if candidate.install_from:
                    steps.append(self._plugin(item, candidate.install_from, ["/plugin marketplace add anthropics/skills"]))
                else:
                    steps.append(self._by_hand(item, name))
            else:
                steps.append(self._codex_skill(item))
        if entries:
            file_name = ".mcp.json" if claude else ".codex/config.toml"
            content = _claude_file(entries) if claude else _codex_file(entries)
            self.files[file_name] = content
            place = "Create the folder .codex first if it does not exist. " if not claude else ""
            steps.append(
                Step(
                    title=f"Create {file_name}",
                    what=f"{place}This file tells {name} which MCP servers belong to this project. It contains the names of your private values, not the values.",
                    why="This way your keys are not written into a file or a command.",
                    where=Where.FILE,
                    file_name=file_name,
                    commands=[content],
                    expect=f"Start {name} in the project folder. " + ("It asks whether to use the servers in this file. Agree." if claude else "It reads this file only if you trust the project when it asks."),
                    check="claude mcp list" if claude else "codex mcp list",
                    check_where=Where.PROJECT,
                    check_expect=", ".join(slug for slug, _ in entries) + " in the list.",
                    if_it_fails="Check that the file has exactly this name, that nothing is missing at its beginning or end, and that you opened a new terminal after saving the values.",
                    skip_when=f"the file {file_name} already exists. Add the new part to it instead",
                )
            )
        page = registries.CLAUDE_MCP_DOCS if claude else registries.CODEX_MCP_DOCS
        intro = f"These steps are for {name} only. They do not change your project's code. Official page: {page}"
        return Section(key="claude" if claude else "codex", title=str(name), intro=intro, steps=steps)

    def _simple_server(self, item: Recommendation, connection: Connection, claude: bool) -> list[Step]:
        slug, technology = self._slug(item.candidate), item.candidate.technology
        # In PowerShell an unquoted -- can disappear before the program sees it.
        program = f'"--" {" ".join(_q(p) for p in connection.command)}'
        if claude:
            command = f"claude mcp add --transport http {slug} {_q(connection.url)}" if connection.url else f"claude mcp add --transport stdio {slug} {program}"
        else:
            command = f"codex mcp add {slug} --url {_q(connection.url)}" if connection.url else f"codex mcp add {slug} {program}"
        key_note = " The registry says that this server can also use a private key. If signing in does not work, follow its website." if connection.may_need_key else ""
        steps = [
            Step(
                title=f"Add the {technology} MCP server",
                what=f"An MCP server lets the assistant work with another program or service. This one {'is an online service' if connection.url else 'is a program that runs on your computer'}.",
                why=item.why,
                where=Where.PROJECT,
                commands=[command],
                links=[x for x in (item.candidate.docs_url or item.candidate.repo_url,) if x],
                expect="A line that says the server was added.",
                check=f"claude mcp get {slug}" if claude else "codex mcp list",
                check_where=Where.PROJECT,
                check_expect=("“Connected”, or “Needs authentication” if you have to sign in first." if claude else f"{slug} in the list."),
                if_it_fails=f"If the command {'claude' if claude else 'codex'} is not found, install {'Claude Code' if claude else 'Codex'} first. To undo this step, run: {'claude' if claude else 'codex'} mcp remove {slug}" + key_note,
            )
        ]
        if connection.url:
            steps.append(
                Step(
                    title=f"Sign in to {technology}",
                    what="Your browser opens and asks you to allow the connection." + ("" if not claude else " In the list, choose the server and then “Authenticate”."),
                    why="The online service must know which account to use. Allow only what you need.",
                    where=Where.CLAUDE if claude else Where.PROJECT,
                    commands=["/mcp" if claude else f"codex mcp login {slug}"],
                    expect="A message that the sign-in worked.",
                    if_it_fails="If your browser does not open, use the link that is shown." + key_note,
                    skip_when="the check above already says that it is connected",
                )
            )
        return steps

    def _with_keys(self, item: Recommendation, connection: Connection, claude: bool) -> list[Step]:
        steps = []
        for setting in connection.settings:
            if setting.name not in {v.name for v in self.values}:
                place = "Your Windows account settings" if self.windows else "The settings file of your terminal"
                self.values.append(PlannedSetting(name=setting.name, what=setting.what, used_by=item.candidate.name, place=place))
            if self.windows:
                read = f'Read-Host "{setting.name}"'
                command = f'[Environment]::SetEnvironmentVariable("{setting.name}", ({read}), "User")'
                check, expect = f"[bool]$env:{setting.name}", "True"
            else:
                shell_file = "~/.zshrc on a Mac, or ~/.bashrc on Linux"
                command = f"export {setting.name}=your-value"
                check, expect = f'[ -n "${setting.name}" ] && echo saved', "saved"
            steps.append(
                Step(
                    title=f"Save {setting.name}",
                    what=f"{setting.what or 'A value that this server needs'}. " + (
                        "The command asks for the value and saves it for your Windows account, so the value itself does not stay in the terminal's history."
                        if self.windows else f"Add this line with your real value to {shell_file} using a text editor. Do not type it into the terminal, because the terminal remembers what you type."
                    ),
                    why=f"The {item.candidate.technology} MCP server needs it. {item.why}",
                    where=Where.TERMINAL if self.windows else Where.FILE,
                    commands=[command],
                    links=[x for x in (item.candidate.docs_url or item.candidate.repo_url,) if x],
                    expect="It asks for the value. After you press Enter there is no message." if self.windows else "Nothing happens until you open a new terminal.",
                    check=check,
                    check_where=Where.TERMINAL,
                    check_expect=f"“{expect}” in a new terminal. The value itself is not shown.",
                    if_it_fails="Open a new terminal. A terminal that was already open does not know new values.",
                    skip_when=f"you saved {setting.name} earlier",
                )
            )
        return steps

    def _plugin(self, item: Recommendation, identifier: str, before: list[str]) -> Step:
        extra = f" This plugin also brings {item.candidate.comes_with} other skills, because its maker offers them only together." if item.candidate.comes_with else ""
        return Step(
            title=f"Add the {item.candidate.name}",
            what="A plugin is an add-on for Claude Code. Type this into Claude Code and not into the terminal." + extra,
            why=item.why,
            where=Where.CLAUDE,
            commands=[*before, f"/plugin install {identifier}"],
            links=[x for x in (item.candidate.docs_url or item.candidate.repo_url,) if x],
            expect="A message that the plugin was installed. Claude Code may ask where to install it: choose this project.",
            check="/plugin",
            check_where=Where.CLAUDE,
            check_expect=f"{identifier.split('@')[0]} among the installed plugins.",
            if_it_fails="Update Claude Code, start it again and repeat the step.",
        )

    def _codex_skill(self, item: Recommendation) -> Step:
        name = item.candidate.identifier
        return Step(
            title=f"Add the {name} skill",
            what="A skill is a set of written instructions for one kind of task. Type this into Codex and not into the terminal.",
            why=item.why,
            where=Where.CODEX,
            commands=[f"$skill-installer {name}"],
            links=[registries.CODEX_SKILL_DOCS],
            expect="A message that the skill was installed.",
            check="/skills",
            check_where=Where.CODEX,
            check_expect=f"{name} in the list.",
            if_it_fails="Start Codex again. If the skill is still missing, follow the official page.",
        )

    def _by_hand(self, item: Recommendation, name: Assistant) -> Step:
        candidate = item.candidate
        return Step(
            title=f"Add the {candidate.name} with its maker's instructions",
            what=f"The registry does not describe completely how to start it, so this app does not guess a command. Look for the instructions for {name}.",
            why=item.why,
            where=Where.BROWSER,
            links=[x for x in (candidate.docs_url, candidate.repo_url) if x],
            expect="The page shows a command or a piece of configuration.",
            check="claude mcp list" if name == Assistant.CLAUDE else "codex mcp list",
            check_where=Where.PROJECT,
            check_expect="The new server in the list.",
            if_it_fails="Leave this tool out for now. The project works without it.",
        )

    def build(self) -> SetupPlan:
        makers: list[Callable[[], Section | None]] = [
            self.preparation, self.python_packages, self.javascript_packages, self.settings, self.others,
            lambda: self.assistant(Assistant.CLAUDE), lambda: self.assistant(Assistant.CODEX),
        ]
        sections = [s for s in (make() for make in makers) if s]
        blockers = [f"{c.topic}: {c.question}" for c in self.analysis.open_conflicts if c.subject in ("technology", "use", "version")]
        return SetupPlan(system=self.system, sections=sections, files=self.files, settings=self.values, blockers=blockers)


def _claude_file(entries: list[tuple[str, Connection]]) -> str:
    servers: dict[str, object] = {}
    for slug, connection in entries:
        if connection.url:
            servers[slug] = {"type": "http", "url": connection.url, "headers": {h: f"${{{s.name}}}" for h, s in connection.headers.items()}}
        else:
            servers[slug] = {
                "type": "stdio", "command": connection.command[0], "args": connection.command[1:],
                "env": {s.name: f"${{{s.name}}}" for s in connection.environment},
            }
    return json.dumps({"mcpServers": servers}, indent=2) + "\n"


def _codex_file(entries: list[tuple[str, Connection]]) -> str:
    # The strings were checked to contain no quotes or backslashes, so JSON notation is valid TOML here.
    blocks = []
    for slug, connection in entries:
        lines = [f"[mcp_servers.{slug}]"]
        if connection.url:
            pairs = ", ".join(f"{json.dumps(h)} = {json.dumps(s.name)}" for h, s in connection.headers.items())
            lines += [f"url = {json.dumps(connection.url)}", f"env_http_headers = {{ {pairs} }}"]
        else:
            names = [s.name for s in connection.environment]
            lines += [f"command = {json.dumps(connection.command[0])}", f"args = {json.dumps(connection.command[1:])}", f"env_vars = {json.dumps(names)}"]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def plan_setup(analysis: ProjectAnalysis, evaluation: Evaluation, choices: dict[str, bool], system: System) -> SetupPlan:
    return _Planner(analysis, evaluation, choices, system).build()
