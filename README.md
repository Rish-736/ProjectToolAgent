# ProjectToolAgent

**Upload the documents of your project. Find out what it needs, what to install and whether it works.**

**Use it now in your browser: <https://projecttoolagent.vercel.app>**

ProjectToolAgent is a free app. Use the website, or run it on your own computer. It reads the plan of a software or
engineering project and guides you from the idea to tested code. You do not need to be an experienced
developer.

![Start page with three upload areas](docs/images/1-upload.jpg)

## What it does for you

1. **Upload** the documents of your project. A context file from ChatGPT or Claude is enough.
2. **Get your plugins.** The next page lists the plugins worth adding to Claude Code or Codex, with the
   commands to copy.

That is all you need. If you want more, these pages are optional:

| Page | What you get |
|---|---|
| **Review** | What the app found in your documents, what is missing and where they contradict each other |
| **All tools** | Everything that was compared, with the reasons |
| **Full setup** | Numbered steps for the whole project, including packages for your code |
| **Testing** | Run the tests of your code and see which planned tests really pass |

At the end you can download one report with everything.

## Website or your own computer?

| | Website | Your own computer |
|---|---|---|
| Installation | None | Python and this app |
| Upload, review, tools, setup, report | Yes | Yes |
| Run the tests of your code | No, a website cannot open your folders | Yes |
| Reading with AI | No | Optional |
| Size of your documents | About 4 MB together | PDF 50 MB, MD 5 MB each |
| Where your documents are kept | On the website, until you delete them or for 30 days after your last change | Only on your computer |

The website has no accounts. Anyone who has the address of your project can open it, so share it with
care, and use your own computer for confidential documents.

## Start in 3 steps (Windows)

1. **Install Python 3.11 or newer** from [python.org](https://www.python.org/downloads/). During the
   installation, tick **Add python.exe to PATH**.
2. **Download this app:** click the green **Code** button at the top of this page, then **Download ZIP**.
   Right-click the downloaded file and choose **Extract All**.
3. **Double-click `start.bat`** in the extracted folder. The first start needs the internet and a little
   patience. Your browser then opens the app.

Windows may warn you, because the file comes from the internet. Choose **More info**, then
**Run anyway**, if you trust this app.

Keep the black window open while you use the app. Close it to stop the app.

<details>
<summary><b>Mac or Linux</b></summary>

Install Python 3.11 or newer, download and extract the app, open a terminal in its folder and run:

```bash
sh start.sh
```

Then open <http://127.0.0.1:8765>. This way of starting has not been tested on a real Mac yet.

</details>

![The plugins page with commands to copy](docs/images/2-plugins.jpg)

## Try it without your own documents

The `samples` folder contains an invented greenhouse project.

1. On the start page, choose `sample_architecture.pdf`, `sample_testing.md` and `sample_context.md`, and
   click **Find my plugins**.
2. Open **Review** and answer the three disagreements. They are there on purpose.
3. The plugins and their commands appear after a few seconds. You do not have to run them.
4. Open **Full setup** and look at the steps. You do not have to run them.
5. Open **Testing**. Enter the full path of the folder `samples\sample_project`, tick the
   box and click **Connect**. Then click **Run this command**. One test fails on purpose. This part
   needs [Node.js](https://nodejs.org/en/download).

## What it looks like

| Your documents disagree? You decide. | Only tools with a reason |
|---|---|
| ![Two documents name different databases](docs/images/2-review.jpg) | ![Four recommended tools](docs/images/3-tools.jpg) |

| Steps you can follow | Real results in plain words |
|---|---|
| ![A setup step with a command to copy](docs/images/4-setup.jpg) | ![An explained test failure](docs/images/5-testing.jpg) |

## Your own documents

| Document | Needed? | What should be in it |
|---|---|---|
| Architecture PDF | One of these three | What you are building: goals, parts, technologies, requirements |
| Testing MD | One of these three | How you will check it: tests, steps, expected results |
| Context MD | One of these three | Details from earlier AI conversations |

An MD file is a plain text file with simple formatting, such as `# Heading`.

**You already discussed your project with Claude Code, Codex or ChatGPT?** Use **Copy prompt** on the
start page and paste the prompt into that conversation. It creates the context file for you.

**For the best results,** use clear headings such as “Functional requirements” and “Technology stack”,
and write one point for each requirement.

**To link your real tests,** put the ID from your test plan into the test's name, for example
`test_tc_01_login` or `TC-01: login works`.

## Is it safe and private?

- On your own computer, your documents stay there. The plugin search sends only public technology names, such as
  “PostgreSQL”, to official websites.
- The app installs nothing. You run every setup command yourself.
- Text that looks like a password or key is hidden. This catches common formats only, so remove
  private keys from your documents yourself.
- **Tests are programs and can do everything you can do on your computer.** The app runs them only when
  you click, but it does not isolate them. Connect only folders you trust.

<details>
<summary><b>Optional: let an AI model read your documents</b></summary>

Normally the app uses fixed rules. An AI model can also find facts in normal sentences and describe
diagrams.

1. Copy the file `.env.example` and name the copy `.env`.
2. Open `.env` in Notepad and fill in one of the options: Claude, OpenAI or a similar service, or a free
   model on your own computer with Ollama.
3. Start the app again, open your project and use **Read the documents with AI**.

Online services may charge you. Your documents are sent to the service only after you agree. Never share
your `.env` file. This part has been tested with stand-in servers only and not yet with a real AI
service.

</details>

## If something goes wrong

| Problem | What to do |
|---|---|
| “Python was not found” | Install Python as described above, then start again. |
| “Your Python is too old” | Install a newer Python, delete the folder `.venv`, then start again. |
| “Port 8765 is already in use” | The app is probably running already. Open <http://127.0.0.1:8765>. |
| “No text could be found in this PDF” | The PDF is a scan. Export it from the program it was written in. |
| Few or no requirements were found | Put them in a list under the heading “Functional requirements”. |
| “Not fully verified” beside a tool | A website did not allow the check. Open the tool to see which one. |
| “The command ended without reporting any test” | Open “Output of the command”. Often a package is missing. |

## Good to know

- It reads documents in English.
- It understands plans for many kinds of projects, but gives install commands only for Python and
  JavaScript packages. For other languages it links to the official pages.
- It can run tests written with pytest, unittest, Vitest, Jest, Playwright, the Node.js test runner, Go
  and Rust.
- It can make mistakes. Every item shows its source, so you can check it.

All known limits are in [PROGRESS.md](PROGRESS.md).

<details>
<summary><b>For developers</b></summary>

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m app
```

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how the app is built and why
- [PROJECT_SPEC.md](PROJECT_SPEC.md): the full specification
- `python -m app.discovery.check_sources`: checks every link and package name in the tool list

</details>

## Author

Made by [Rish-736](https://github.com/Rish-736).

## License

The code in this repository is under the [MIT License](LICENSE): you may use, change and share it,
as long as you keep the license text.

The app reads PDFs with PyMuPDF, which is installed separately and has its own license (AGPL or
commercial). If you share or host the app together with PyMuPDF, follow that license too.
