"""ChatGPT-style files, and the page that answers with plugins and their install commands."""

import pytest

from app.models.project import Certainty
from tests.conftest import md, run
from tests.test_web import upload

TEXT = """# PROJECT_CONTEXT

**Project:** Bird Counter\\
**Status words:** CONFIRMED, PROPOSED, UNKNOWN

## 1.3 User profile

  -----------------------------------------------------------------------
  Experience / project    Details                 Status
  ----------------------- ----------------------- -----------------------
  Old drone               ESP32 and MAVLink       CONFIRMED earlier

  Old board               Zephyr                  CONFIRMED earlier
  -----------------------------------------------------------------------

## 2.4 Module specifications

### M01 --- Photo intake

Responsibilities:

-   Accept photos of birds.
-   Keep the original photo.

  -----------------------------------------
  Size                Use
  ------------------- ---------------------
  Small               Lists of
                      photos
  -----------------------------------------

### M02 --- Counting

Responsibilities:

-   Count birds in each photo.

# 3. Technology stack

  Technology   Use        Status
  ------------ ---------- --------------------------------
  Python       Backend    PROPOSED; exact version UNKNOWN
  Supabase     Database   PROPOSED
  Search       Find it    CONFIRMED capability requirement

# 10. Tooling and integration capabilities required

  -----------------------------------------------------------------------
  Capability              Why                     Limits
  ----------------------- ----------------------- -----------------------
  Technical documentation Check library versions  Official pages first
  lookup

  PDF/DOCX processing     Read reports            Keep the facts
  -----------------------------------------------------------------------
"""


def test_tables_made_of_spaces_keep_rows_columns_and_lines():
    document = md(TEXT)
    rows = [b for b in document.blocks if b.cells]
    lookup = next(b for b in rows if "documentation" in b.text)
    assert lookup.cells == {"Capability": "Technical documentation lookup", "Why": "Check library versions", "Limits": "Official pages first"}
    assert TEXT.splitlines()[lookup.line - 1].strip().startswith("Technical documentation")
    assert lookup.path == ["10. Tooling and integration capabilities required"]
    assert not any("---" in b.text and b.kind == "heading" and not b.text.startswith("M0") for b in document.blocks)


@pytest.mark.parametrize("text", [
    "# A\n\n```\n  a    b\n  ---- ----\n  1    2\n```\n",
    "# A\n\nText\n\n---\n\nMore text\n",
    "# A\n\n---- ----\n",
    "# A\n\n  -------------\n  a    b\n  ---- ----\n  never closed\n",
    "| a | b |\n|---|---|\n| 1 | 2 |\n",
])
def test_other_dashes_are_left_alone(text):
    from app.ingestion.text_tables import take_tables

    if "never closed" in text:
        take_tables(text)  # must not fail
    else:
        assert take_tables(text) == (text, [])


def test_the_analysis_understands_the_file():
    analysis = run(context=TEXT)
    assert (analysis.name, analysis.name_certainty) == ("Bird Counter", Certainty.DOCUMENTED)
    assert [m.name for m in analysis.modules] == ["Photo intake", "Counting"]
    assert analysis.modules[0].description.startswith("Accept photos of birds.")
    found = {t.name: t.certainty for t in analysis.technologies}
    assert found == {"Python": Certainty.PROPOSED, "Supabase": Certainty.PROPOSED}


def test_the_plugin_page_gives_commands(client, monkeypatch):
    from app.discovery import engine, registries
    from app.discovery.web import Reply
    from app.models.discovery import Check

    entries = {n: {"name": n, "description": f"About {n}"} for n in ("context7", "supabase")}
    monkeypatch.setattr(registries, "plugins", lambda web: Reply(Check.CONFIRMED, entries))
    monkeypatch.setattr(registries, "claude_skills", lambda web: Reply(Check.CONFIRMED, {"pdf": "https://github.com/anthropics/skills"}))
    monkeypatch.setattr(registries, "claude_skill_plugins", lambda web: {"pdf": ("document-skills@anthropic-agent-skills", 3)})
    monkeypatch.setattr(registries, "codex_skills", lambda web: Reply(Check.UNKNOWN))
    for name in ("package", "mcp_server", "software"):
        monkeypatch.setattr(engine.registries, name, lambda *a: Reply(Check.UNKNOWN))

    answer = upload(client, {"context": ("c.md", TEXT.encode())}).json()
    assert answer["next"] == answer["redirect"] + "/plugins"
    assert "data-auto" in client.get(answer["next"]).text
    client.post(answer["redirect"] + "/tools")
    page = client.get(answer["next"]).text
    assert "data-auto" not in page and "Plugins for Bird Counter" in page
    now, later = page.split("Add these only if", 1)
    assert "/plugin install context7@claude-plugins-official" in now
    assert "/plugin install document-skills@anthropic-agent-skills" in now
    assert "/plugin install supabase@claude-plugins-official" in later and "supabase@" not in now

    moved = client.post(answer["redirect"] + "/assistants", data={"assistant": "Codex", "page": "plugins"}, follow_redirects=False)
    assert moved.headers["location"] == answer["next"]
    assert "/plugin install" not in client.get(answer["next"]).text


def test_the_page_opens_without_flashing_white(client):
    page = client.get("/").text
    assert page.index("theme.js") < page.index("style.css") and "data-theme-button" in page
