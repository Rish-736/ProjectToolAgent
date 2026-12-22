# Architecture

## How a project moves through the app

```text
PDF / MD files
  -> ingestion/   check the file, read it into blocks (heading, list item, table row, code)
                  with page or line numbers, hide secrets
  -> analysis/    requirements, technologies, modules, tests, topics
                  -> disagreements between documents, and gaps
  -> ai/          only when the user asks: a model reads the same blocks; each finding must quote
                  its block, or it is discarded
  -> discovery/   only when the user asks: needs -> official sources -> candidates with evidence
  -> evaluation/  hard rule -> points -> duplicates -> verdict; needs no internet
  -> setup/       chosen tools -> numbered steps and files; writes commands, never runs them
  -> execution/   connected folder -> commands -> approved run -> results -> linked to documented tests
  -> storage.py   output/<project id>/  documents.json, analysis.json, ai_review.json,
                  answers.json, assistants.json, setup.json, discovery.json,
                  testing.json, runs/, pages/
  -> main.py      web pages and downloads; the user's answers are applied when a page is shown
  -> reporting/   final_report.py: the 21 sections; report_generator.py: building blocks and guide
```

| Path | Job |
|---|---|
| `app/models/document.py` | A document after reading. `SourceRef` points to a page or line. |
| `app/models/project.py` | The analysis result, including certainty and test status. |
| `app/analysis/technologies.json` | Known technologies. Add names here without changing code. |
| `app/analysis/conflict_detector.py` | Finds disagreements and applies answers. |
| `app/ai/providers.py` | The only code that talks to AI services. |
| `app/ai/reviewer.py` | Checks each AI finding against the documents. |
| `app/discovery/needs.py` | Works out needs. Does not know any registry. |
| `app/discovery/sources.json` | Official home of each technology. Check it with `python -m app.discovery.check_sources`. |
| `app/discovery/registries.py` | Reads PyPI, npm, GitHub, the MCP registry and the plugin and skill lists. |
| `app/evaluation/relevance_filter.py` | The hard rule: no reason in the documents, no recommendation. |
| `app/evaluation/redundancy_checker.py` | Keeps one tool for each job. |
| `app/evaluation/compatibility.py` | Compares needed and used versions of Node.js and Python. |
| `app/evaluation/ranking.py` | Points and verdicts. |
| `app/setup/planner.py` | Writes the setup steps, `.env.example`, `.mcp.json` and `.codex/config.toml`. |
| `app/execution/repository_inspector.py` | Reads a folder and builds the test commands. Runs nothing. |
| `app/execution/test_runner.py` | The only code that starts programs of the project. |
| `app/execution/result_readers.py` | Reads the result formats of eight test tools. |
| `app/execution/result_mapper.py` | Decides which documented test passed. |
| `app/execution/failure_analyzer.py` | Explains common errors. |
| `prompts/write_test.md`, `prompts/fix_failure.md` | Prompts for a coding assistant. |
| `prompts/ai_*.md` | Instructions for the AI model. |
| `prompts/project_context_extraction.md` | The context prompt. This is its only copy. |
| `frontend/` | HTML templates, one stylesheet, one script. No build step. |

## Decisions

1. **FastAPI and plain HTML instead of Streamlit.** The interface needs a real copy button, errors
   beside each upload, and later test runs with live status. Streamlit also installs many more
   packages.
2. **Fixed rules first, AI as an optional extra.** Rules are repeatable, free and private, but they
   read structure, not meaning. AI findings are stored apart, marked in the interface and report,
   and can be removed. They never change what the rules found.
3. **Certainty is stored with each item** and is never raised automatically.
4. **Disagreements are questions.** The app never picks a side. Affected items are marked as
   disputed until the user answers. Answers are stored apart from the analysis, so they can be
   changed and survive a new upload.
5. **Merging is strict.** Two requirements are merged only when they share an ID or the same words.
   A duplicate is a smaller problem than a lost requirement.
6. **PASS and FAIL exist as statuses, but nothing in Milestone 1 can set them.** If a document says
   a test passed, that is shown as the document's claim.
7. **Diagrams are shown, not interpreted.** Affected pages are listed and rendered for the user.
8. **An AI finding needs a quote that is really in the document.** This stops invented facts. It does
   not stop misunderstandings, so AI findings count as inferred. Open questions have no quote.
9. **Needs before tools.** `needs.py` runs before any lookup, so no reason can be invented for a tool
   that is merely popular. Each candidate points to a need, and each need to a document.
10. **MCP servers come only from the maker of the technology.** The registry accepts anyone, and a
    search for “stripe” finds 26 servers of which one belongs to Stripe. The registry does verify who
    owns a namespace, so `sources.json` lists exact names in namespaces owned by the maker.
11. **“Could not check” is not “missing”.** Many sites block programs. Only a clear “not found” counts
    as missing.
12. **Unfamiliar names are not looked up.** They may be internal product names, and similar package
    names are a known way to spread harmful software.
13. **Judging is separate from searching.** The evaluation is not stored. It is made again each time a
    page is shown, so a new answer or assistant changes the result at once.
14. **The documents' own choices are never rejected.** The app checks them and points out problems.
    Verdicts on additions are kept apart from them, so the list of additions stays short.
15. **There is a fifth verdict, “waiting for you”.** While documents disagree about a technology, any
    verdict would silently pick a side.
16. **Help for the AI assistant is optional at most unless the documents ask for it.** Using a
    technology does not show that its MCP server is needed.
17. **For several assistants, the fewest tools that cover all of them are chosen.** One MCP server for
    both beats one plugin and one skill.
18. **Registry text is treated as dangerous when it goes into a command.** Names, versions, arguments
    and addresses must match strict patterns. If anything does not match, or a start command is not
    fully described, the step links to the maker's instructions and gives no command.
19. **Private values never appear in a command.** Terminals keep a history. On Windows the step asks for
    the value with `Read-Host`. Configuration files contain only the names of the values.
20. **Names are quoted, and `--` is written as `"--"`.** PowerShell gives an unquoted `@` its own meaning.
    For programs that npm installs as PowerShell scripts, it also removes an unquoted `--`.
21. **No installation script.** There are only a few commands, and a script would hide what happens
    and could be blocked by Windows. Running commands with approval belongs to a later milestone.
22. **Version from the documents first, then the newest one that runs on the project's Node.js or
    Python.** Each command names the exact version that was checked.
23. **PASS needs proof.** It needs a finished run, a result in a format made for programs, a clear link
    to the documented test, and project files that have not changed since. Otherwise the status is
    NOT RUN, with the reason. No result at all is never a success, whatever the exit code says.
24. **Links are strict.** The ID in the test's name, the exact name of code in the document, or the
    user's confirmation. Similar words only lead to a suggestion.
25. **Commands are built by the app** and never taken from documents or `package.json` scripts. Pressing
    the button sends a fingerprint of the shown command. The app builds the command again and runs it
    only if the fingerprint still matches.
26. **Not a sandbox, and the page says so.** The protections are approval, no shell, no `npx`, a time
    limit that also ends child processes, no keyboard input, and an environment without private values.
    A container would isolate more, but it needs Docker, which beginners rarely have.
27. **Output goes to a file and not through a pipe,** so a forgotten child process cannot block the app.
28. **Tests that change a connected board are not run.** `pio test` can write firmware to hardware.
29. **The app writes prompts and not code.** Writing missing tests and corrections is left to the user's
    coding assistant, which can see the whole project and asks for approval itself.
30. **IDs that the app makes for tests come from their text.** With running numbers, a result could move
    to another test after a new upload.
31. **An empty report section says why it is empty.** “Not known yet” and “nothing is needed” are
    different answers, and mixing them up would be misleading.
32. **Only this computer can connect.** The app listens on 127.0.0.1, checks the host name, and
   refuses form posts from other websites.

## Points

| Criterion | Full points | Fewer points when |
|---|---|---|
| Your documents need it (3) | A document names the technology, describes tests, or asks for the help | 2: found by AI. 1: only an idea, help nobody asked for, or unclear which part needs it |
| It helps building or testing (2) | The work depends on it | 1: the benefit depends on something undecided |
| Nothing you have already does this (2) | No other tool does the job | 1: the language has a simpler built-in tool. 0: a better option was kept |
| It fits and is maintained (2) | Every check confirmed | 1: something unconfirmed, no update for two years, or unknown version. 0: wrong version or marked as outdated |
| The effort is worth it (1) | Little setup | 0: needs an account or key and nobody asked for it |

8 to 10 can be recommended, 6 or 7 is optional at most, 5 or fewer is rejected. The hard rule and the
duplicate check apply whatever the points.

## Adding a technology

1. Add the name to `app/analysis/technologies.json` so that documents mentioning it are understood.
2. Add its official documentation, packages and servers to `app/discovery/sources.json`.
   Optional entries: `starter` (official command for a new project), `also` (packages that belong
   together), `settings` (names for `.env.example`) and `check` (shows whether it is installed).
3. Run `python -m app.discovery.check_sources`. It asks the live sites whether each entry exists.

## Packages and why each is needed

| Package | Reason |
|---|---|
| fastapi, uvicorn | Web pages and the local server that delivers them |
| python-multipart | FastAPI needs it to receive uploaded files |
| jinja2 | HTML templates that escape document text safely |
| pydantic | Checked data models and JSON |
| pymupdf | PDF text, tables and page pictures |
| markdown-it-py | Markdown with line numbers |
| httpx2 | Requests to registries and OpenAI-format AI services. The anthropic package needs it anyway |
| anthropic | Official library for Claude |
| vercel-blob | Storage for the public website. The local app does not use it |
| pytest | Tests only |

**License note:** PyMuPDF is offered under the AGPL or a commercial license. That is fine for
personal use. This app is also offered as a public website, so its complete source stays public in this
repository, and every page of the website links to it.

## The public website

The same code runs on Vercel (`vercel.json`). `config.HOSTED` turns on what a public website needs:

- `app/hosted.py` keeps each project as one packed file in private Vercel Blob storage. Each request works
  in its own temporary folder, and a change is saved before the answer is sent.
- The random address of a project is its key. There are no accounts and no list of all projects.
- Connecting folders, running tests and AI reading are switched off on the server, not only hidden.
- `/cleanup` runs once a day and deletes projects without changes for 30 days.
- Uploads are limited to about 4 MB together, because Vercel accepts at most 4.5 MB per request.
- If two people change the same project in the same second, the later change wins.

## Changes from the structure in the specification

- `md_reader`, `pdf_reader`, `document_processor` and the `models` package follow it.
- `execution/` has no installer. The app writes setup commands and the user runs them.
- `discovery/` is organized by step (needs, registries, engine) and not by type of tool, because every
  type goes through the same steps. `ai/` was added.
- `technology_extractor`, `test_case_extractor`, `conflict_detector` and `storage` were added.
- `uploads/` is not used. Original files are not kept, only the text read from them.
