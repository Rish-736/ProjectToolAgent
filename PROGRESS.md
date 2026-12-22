# Progress

| Milestone | State |
|---|---|
| 1. Document analyzer, with the context prompt feature | Done, 22 December 2026 |
| 1b. Optional AI reading | Done, 22 December 2026. Not yet tried with a real AI service |
| 2. Tool discovery | Done, 22 December 2026 |
| 3. Recommendation engine | Done, 22 December 2026 |
| 4. Installation generator | Done, 22 December 2026 |
| 5. Testing engine | Done, 22 December 2026 |
| 6. Complete application | Done, 22 December 2026 |

## Milestone 1: what works

- Upload of the architecture PDF, testing MD and optional context MD, together or one at a time.
- Checks for wrong, empty, damaged, protected, scanned and oversized files.
- Extraction of requirements, modules, technologies, tests, topics and undecided points, each with
  its page or line.
- Links between tests and requirements. Links found by similar wording are marked as suggestions.
- Disagreements between documents, with questions the user can answer.
- Context prompt with a copy button and instructions.
- Markdown report and JSON download.

## AI reading: what works

- Claude, any service with the OpenAI chat format, and local models such as Ollama.
- Each finding must quote the document. Findings with a wrong quote are discarded and counted.
- Agreement before every reading, and separate agreement for pictures.

## Milestone 2: what works

- Needs worked out from technologies, tests and the context file, linked to requirements and tests.
- Candidates: packages (PyPI, npm), software, MCP servers, Claude Code plugins, Claude Code skills and
  Codex skills.
- Version, last update, license, needed runtime and sign-in, where the source publishes them.
- Evidence for each candidate: what was checked, where, and the result.

## Milestone 3: what works

- Points for five criteria, each with a reason, and the verdicts ESSENTIAL, RECOMMENDED, OPTIONAL,
  REJECTED and WAITING FOR YOU.
- The hard rule: a tool without a reason in the documents is rejected whatever its points.
- One tool for each job. The needed Node.js or Python version can change which one is kept.
- The fewest AI integrations for the assistants you use.
- “No additional MCP servers, plugins or skills are necessary” as a normal result.
- Remarks about the plan: two tools for one job, and versions that suit all chosen packages.
- `tool_recommendations.json` download and sections in the report.

## Milestone 4: what works

- Numbered steps for the computer, Python and JavaScript packages, settings, services, Claude Code and
  Codex, for Windows and for Mac or Linux.
- Each step has a reason, a place, an expected result, a check and help for failures.
- A choice of which additional tools to include.
- An older package version when the newest one does not run on the project's Node.js or Python.
- `.env.example`, `.mcp.json` and `.codex/config.toml`, only when they are needed.
- `SETUP_GUIDE.md` download and a section in the report.

Tried for real on Windows on 22 December 2026: npm and pip commands as dry runs, `claude mcp add`,
`claude mcp get`, `claude mcp list` and the generated `.mcp.json` format in a separate Claude Code
configuration.

## Milestone 5: what works

- Connecting a project folder and finding its parts, packages and test commands without running anything.
- Running approved commands for pytest, unittest, Vitest, Jest, Playwright, the Node.js test runner, Go
  and Rust, with live output, a stop button and a time limit.
- Real results linked to the documented tests, with a reason for each status.
- Suggestions for tests that look related, which count only after the user confirms them.
- A record of checks that only a person can do.
- Plain explanations of common failures with file and line.
- Prompts for a coding assistant to write a missing test or correct a failure.
- “Not ready yet” with the open points, until every documented test is proven.
- `test_plan.json` download, and the results in the report.

Tried for real on Windows on 22 December 2026 with pytest, unittest, Vitest, Jest, Playwright (without a
browser) and the Node.js test runner. The engine also ran this project's own tests.

## Milestone 6: what works

- A list of earlier projects on the start page, with a link to the next step and a way to delete them.
- `PROJECT_SETUP_AND_VALIDATION_REPORT.md` with the 21 sections of the specification. A section says
  “Not known yet” when a step has not been done.
- Start files for Windows (`start.bat`) and for Mac and Linux (`start.sh`), which also install new
  packages after an update and check the version of Python.
- The complete journey with the sample project was tried in a browser on 22 December 2026.

## Known limitations

- `start.sh` has not been run on a real Mac or Linux computer.
- **Go and Rust results were tested with example output only**, because neither is installed on the
  development computer.
- The tests of Java, C++, C#, PHP, Ruby, Dart and firmware cannot be run yet. The page says so.
- Custom test commands in `package.json` are shown but not run.
- Running tests is not isolated from the computer.
- The public website cannot run tests or read with AI, and takes about 4 MB of documents at a time.
- The app does not watch for changes. The user starts each run.
- The app does not write tests or corrections itself. It gives prompts for a coding assistant.

- **Codex commands were not run**, because Codex is not installed on the development computer. They
  follow its official documentation. Mac and Linux commands, plugins and skills were not run either.
- Commands for packages exist only for Python and JavaScript. Other languages get official links.
- The app does not know the folders of your project, so it says when a command belongs to the server
  or the website part.

- **AI reading was tested with stand-in servers only.** No real AI service has been called, so the
  quality of real answers is unknown.
- Tools can be found only for the technologies in `sources.json`. Other names are listed as not
  looked up.
- Only PyPI and npm packages are checked in detail. For C++, Rust, Go, Java and others, the official
  documentation and source code are checked, not single packages.
- Version checks cover Node.js and Python only, and only the newest version of each package.
- Duplicates among technologies in the plan are found for nine common jobs only.
- The points follow fixed rules. They were tried on a few invented projects, not on real ones.
- Compatibility with Claude Code and Codex is judged from documented connection types. Nothing was
  installed or tried.
- GitHub allows 60 anonymous lookups an hour. After that, some checks say “could not check”.

- Fixed rules read the documents, so unusual layouts or long prose can lead to missed or wrong
  items. Lists, tables and clear headings work best.
- Disagreements are found for versions, main technologies, “use / do not use”, requirements with
  the same ID or different numbers, and expected test results. Others are missed.
- Diagrams and scanned pages are reported, not understood.
- English documents only.
- PDFs with several text columns have not been tested.
- The PDF samples used in testing were generated by this project, not taken from real projects.
- A technology name outside `technologies.json` is found only in a technology table or list.

## Plan changes

- The context prompt, the optional context upload and the comparison of documents were added to
  Milestone 1.
- AI reading was added between Milestones 1 and 2 at the user's request.
- Installation commands stay in Milestone 4. Milestone 2 gives exact names and sources only.
- Installing with approval inside the app was left out of Milestone 4. It is
  still open.
