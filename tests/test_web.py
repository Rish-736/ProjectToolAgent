import json
import re

import pytest

from app import config


def upload(client, files, url="/projects"):
    return client.post(url, files={k: (n, d, "application/octet-stream") for k, (n, d) in files.items()})


@pytest.fixture
def project(client, sample_files):
    response = upload(client, sample_files)
    assert response.status_code == 200, response.text
    return response.json()["redirect"]


def test_home_shows_uploads_and_the_prompt_from_its_file(client):
    page = client.get("/").text
    for name in ("architecture", "testing", "context"):
        assert f'name="{name}"' in page
    assert "Copy prompt" in page and "Already discussed your project" in page
    assert "Prioritize completeness, accuracy, traceability" in page


def test_prompt_covers_what_the_specification_asks():
    prompt = config.PROMPT_FILE.read_text(encoding="utf-8")
    for needed in (
        config.CONTEXT_FILENAME, "CONFIRMED", "PROPOSED", "ASSUMPTION", "UNKNOWN", "Do not invent", "API keys",
        "PROJECT OVERVIEW", "ARCHITECTURE", "module", "FUNCTIONAL REQUIREMENTS", "TECHNOLOGY STACK", "dependencies",
        "DEVELOPMENT ENVIRONMENT", "TESTING", "CONSTRAINTS", "KNOWN RISKS", "PROGRESS", "MISSING INFORMATION", "TOOLING",
    ):
        assert needed in prompt, needed


def test_prompt_is_stored_once():
    marker = "Senior Software Architect, Technical Analyst"
    copies = [
        p for folder in ("app", "frontend", "prompts") for p in (config.ROOT / folder).rglob("*")
        if p.is_file() and p.suffix != ".pyc" and marker in p.read_text(encoding="utf-8", errors="ignore")
    ]
    assert copies == [config.PROMPT_FILE]


def test_full_journey_with_three_documents(client, project):
    page = client.get(project).text
    assert "Greenhouse Guardian" in page
    assert "3 disagreements to settle" in page
    assert "Architecture PDF, page 2" in page and "Context file, line 22" in page
    assert client.get(f"{project}/pages/1").headers["content-type"] == "image/png"
    assert client.get(f"{project}/pages/2").status_code == 404


def test_answer_is_saved_can_be_changed_and_reaches_the_downloads(client, project):
    def answer(value):
        return client.post(f"{project}/answers", data={"key": "choice:relational database", "answer": value}, follow_redirects=False)

    assert answer("MySQL").status_code == 303
    assert "2 disagreements to settle" in client.get(project).text
    data = client.get(f"{project}/json").json()
    assert {t["name"]: t["ruled_out"] for t in data["technologies"]}["PostgreSQL"] is True
    assert "resolved by you: MySQL" in client.get(f"{project}/report").text
    answer("PostgreSQL")
    assert "resolved by you: PostgreSQL" in client.get(f"{project}/report").text
    answer("")
    assert "3 disagreements to settle" in client.get(project).text
    answer("Something invented")
    assert "3 disagreements to settle" in client.get(project).text


def test_report_and_json_downloads(client, project):
    report = client.get(f"{project}/report")
    assert "PROJECT_SETUP_AND_VALIDATION_REPORT.md" in report.headers["content-disposition"]
    for part in ("## 3. Extracted requirements", "## 19. Requirement-to-test mapping", "FR-01", "NOT IMPLEMENTED", "No test of the project has been run"):
        assert part in report.text
    assert client.get(f"{project}/json").json()["name"] == "Greenhouse Guardian"


@pytest.mark.parametrize("name", ["architecture", "testing", "context"])
def test_each_document_works_alone(client, sample_files, name):
    response = upload(client, {name: sample_files[name]})
    assert client.get(response.json()["redirect"]).status_code == 200


def test_context_is_optional(client, sample_files):
    files = {k: v for k, v in sample_files.items() if k != "context"}
    page = client.get(upload(client, files).json()["redirect"]).text
    assert "No clear disagreements were found" in page


def test_a_document_can_be_added_later(client, sample_files):
    url = upload(client, {"architecture": sample_files["architecture"]}).json()["redirect"]
    assert "No testing file was uploaded" in client.get(url).text
    assert upload(client, {"testing": sample_files["testing"]}, f"{url}/documents").json()["redirect"] == url
    page = client.get(url).text
    assert "No testing file was uploaded" not in page and "TC-01" in page
    assert client.get(f"{url}/pages/1").status_code == 200  # diagram pages survive


def test_upload_problems_name_the_file(client, sample_files):
    response = upload(client, {"architecture": ("a.pdf", b"nope"), "testing": sample_files["testing"]})
    assert response.status_code == 400 and list(response.json()["errors"]) == ["architecture"]
    assert not config.OUTPUT_DIR.exists()
    assert upload(client, {"testing": ("", b"")}).status_code in (400, 422)


def test_document_text_cannot_inject_html(client):
    text = b"# <script>alert(1)</script> Tool\n## Requirements\n- FR-1: The page must show <img src=x onerror=alert(1)> | pipes\n"
    url = upload(client, {"context": ("c.md", text)}).json()["redirect"]
    assert "<img src=x" not in client.get(url).text and "<script>alert" not in client.get(url).text
    assert not re.search(r"<(img|script)", client.get(f"{url}/report").text)


def test_secrets_are_not_stored(client):
    text = b"# X\n## Setup\nThe password: hunter2!x is used.\n"
    url = upload(client, {"context": ("c.md", text)}).json()["redirect"]
    stored = "".join(p.read_text(encoding="utf-8") for p in config.OUTPUT_DIR.rglob("*.json"))
    assert "hunter2" not in stored + client.get(url).text


def test_other_websites_and_bad_addresses_are_refused(client):
    assert client.post("/projects", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/projects/unknown").status_code == 404
    assert client.get("/projects/" + "a" * 16).status_code == 404
    assert client.get("/projects/..%5C..%5Csecret/json").status_code == 404


def test_stored_json_is_valid(client, project):
    folder = config.OUTPUT_DIR / project.rsplit("/", 1)[1]
    assert json.loads((folder / "analysis.json").read_text(encoding="utf-8"))["id"] == folder.name


def test_open_disagreements_mark_the_items_they_affect(client, project):
    page, report = client.get(project).text, client.get(f"{project}/report").text
    assert page.count(">disputed</a>") == 4  # FR-02, PostgreSQL, MySQL and Node.js
    assert report.count("(DISPUTED)") >= 4
    for key, value in [("version:node.js", "Node.js 22"), ("choice:relational database", "MySQL")]:
        client.post(f"{project}/answers", data={"key": key, "answer": value})
    assert client.get(project).text.count(">disputed</a>") == 1


# Project list and final report


def test_project_list_opens_and_deletes(client, project, sample_files):
    second = upload(client, {"context": ("c.md", b"# Second Tool\n## Overview\nSmall.\n")}).json()["redirect"]
    page = client.get("/").text
    assert page.index("Second Tool") < page.index("Greenhouse Guardian") and f'href="{project}"' in page
    keep = config.OUTPUT_DIR.parent / "own.txt"
    keep.write_text("x")
    assert client.post(f"{second}/delete", follow_redirects=False).status_code == 303
    assert client.get(second).status_code == 404 and client.get(project).status_code == 200 and keep.exists()
    assert "Second Tool" not in client.get("/").text
    assert client.post("/projects/..%5C..%5Cx/delete").status_code == 404


def test_a_damaged_project_does_not_block_the_start_page(client, project):
    (config.OUTPUT_DIR / ("b" * 16)).mkdir()
    (config.OUTPUT_DIR / ("b" * 16) / "analysis.json").write_text("{broken")
    page = client.get("/")
    assert page.status_code == 200 and "Greenhouse Guardian" in page.text


def test_final_report_has_the_21_sections_of_the_specification(client, project):
    wanted = [
        "Executive project summary", "Architecture analysis", "Extracted requirements", "Technology stack", "Existing dependencies",
        "Missing dependencies", "Essential package recommendations", "Recommended MCP servers", "Claude Code integrations", "Codex integrations",
        "AI coding skills", "Rejected recommendations and reasons", "Compatibility analysis", "Official installation links", "Installation commands",
        "Configuration instructions", "Environment variable requirements", "Testing strategy", "Requirement-to-test mapping",
        "Potential implementation risks", "Pre-development checklist",
    ]
    report = client.get(f"{project}/report").text
    assert re.findall(r"^## (\d+)\. (.+)$", report, re.M) == [(str(i), n) for i, n in enumerate(wanted, 1)]
    assert report.count("Not known yet.") == 12  # before the search, tool sections say so and do not claim "none"
    assert "- [ ] All disagreements" in report and "- [x] Architecture PDF" in report
