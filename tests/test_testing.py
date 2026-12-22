"""The testing engine. Small real programs are started in temporary folders."""

import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app import config, storage
from app.execution import repository_inspector, result_readers, testing
from app.execution.failure_analyzer import explain
from app.execution.repository_inspector import FolderError, fingerprint, inspect, open_folder
from app.execution.result_mapper import check_tests, missing_for_ready
from app.execution.test_runner import Job, clean_environment
from app.models.project import TestStatus
from app.models.testing import Outcome, Result, Run, RunState, Suite, TestingState
from tests.conftest import run
from tests.test_web import project  # noqa: F401  (a fixture)

P, F, S = Outcome.PASSED, Outcome.FAILED, Outcome.SKIPPED
DOC = "# T\n## Unit tests\n### TC-1: Valve opens\nExpected: The valve is open\n### TC-11: Valve closes\nExpected: The valve is closed\n"


def write(root: Path, **files: str) -> Path:
    for name, text in files.items():
        path = root / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


@pytest.fixture
def code(tmp_path, monkeypatch) -> Path:
    """A project folder whose tests run with the Python that runs these tests."""
    monkeypatch.setattr(repository_inspector.shutil, "which", lambda name: sys.executable if name.startswith("python") else None)
    (tmp_path / "code").mkdir()
    return tmp_path / "code"


def execute(root: Path, suites: list[Suite], limit: float = 60) -> list[Run]:
    job = Job(root, suites, lambda r: None, limit)
    job.thread.start()
    job.thread.join(limit + 30)
    return job.runs


def script(text: str, tool: str = "unittest") -> Suite:
    return Suite(key="k", tool=tool, folder=".", command=[sys.executable, "-c", text], shown="x")


# The folder


def test_folder_must_be_one_project(tmp_path):
    for text, message in [
        ("", "Enter the full path"), ("relative/path", "full path"), (str(tmp_path / "none"), "does not exist"),
        (Path(tmp_path).anchor, "too general"), (str(Path.home()), "too general"),
    ]:
        with pytest.raises(FolderError, match=message):
            open_folder(text)
    file = tmp_path / "a.txt"
    file.write_text("x")
    with pytest.raises(FolderError, match="file"):
        open_folder(str(file))
    assert open_folder(f'"{tmp_path}"') == tmp_path.resolve()  # Windows copies paths with quotes


def test_inspection_reads_packages_and_runs_nothing(code):
    write(
        code, requirements_dot_txt="Flask==3.0\n# note\n-r other.txt\npsycopg[binary]>=3\n", test_a_dot_py="raise SystemExit('must not run')",
        web__package_dot_json=json.dumps({"dependencies": {"react": "^19"}, "devDependencies": {"vitest": "^5"}}),
        web__node_modules__x__package_dot_json="{}", web__a_dot_test_dot_js="",
    )
    found = inspect(code)
    assert [(p.folder, p.language) for p in found.parts] == [(".", "Python"), ("web", "JavaScript")]
    assert found.parts[0].packages == {"flask": "==3.0", "psycopg": ">=3"}
    assert found.suites[0].tool == "pytest" and "no .venv" in found.suites[0].warnings[0]


def test_javascript_tools(code, monkeypatch):
    monkeypatch.setattr(repository_inspector.shutil, "which", lambda name: "node" if name == "node" else None)
    write(code, a__package_dot_json='{"devDependencies": {"jest": "1"}}', a__x_dot_test_dot_js="", a__node_modules__jest__bin__jest_dot_js="")
    write(code, b__package_dot_json='{"devDependencies": {"vitest": "1"}}', b__x_dot_spec_dot_ts="")
    write(code, c__package_dot_json='{"scripts": {"test": "rimraf / && mocha"}}')
    write(code, d__package_dot_json="{}", d__x_dot_test_dot_mjs="import 'node:test'")
    found = inspect(code)
    suites = {s.key: s for s in found.suites}
    assert suites["Jest:a"].problem == "" and suites["Jest:a"].command[0] == "node"
    assert "npm install" in suites["Vitest:b"].problem
    assert suites["Node.js test runner:d"].command == ["node", "--test"]
    assert "does not run custom commands" in found.notes[0] and "delete" in found.notes[0]
    assert not any("rimraf" in " ".join(s.command) for s in found.suites)


def test_firmware_is_not_run(code):
    found = inspect(write(code, platformio_dot_ini="[env]"))
    assert found.suites == [] and "connected board" in found.notes[0]


def test_fingerprint_follows_code_but_not_installed_packages(code):
    write(code, a_dot_py="1")
    before = fingerprint(code)
    write(code, node_modules__x_dot_js="1", notes_dot_txt="1")
    assert fingerprint(code) == before
    write(code, a_dot_py="22")
    assert fingerprint(code) != before


# Running


def test_real_pytest_run(code):
    write(code, test_a_dot_py="import pytest\ndef test_tc_1(): pass\ndef test_bad(): assert {'a': 1} == {'a': 2}\n@pytest.mark.skip\ndef test_later(): pass\n")
    result = execute(code, inspect(code).suites)[0]
    assert (result.state, result.exit_code) == (RunState.FINISHED, 1)
    assert [(r.name, r.file, r.outcome) for r in result.results] == [("test_a.test_tc_1", "test_a.py", P), ("test_a.test_bad", "test_a.py", F), ("test_a.test_later", "test_a.py", S)]
    assert explain(result.results[1], code).place == "test_a.py, line 3"
    assert not list(code.rglob("__pycache__")) and not (code / ".pytest_cache").exists()  # the project stays clean


def test_real_unittest_run(code):
    write(code, test_a_dot_py="import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): print('noise')\n    def test_doc(self):\n        '''Words'''\n        self.assertEqual(1, 2)\n    @unittest.skip('x')\n    def test_skip(self): pass\n")
    suite = Suite(key="u", tool="unittest", folder=".", command=[sys.executable, "-m", "unittest", "discover", "-v"], shown="x")
    result = execute(code, [suite])[0]
    assert {r.name.rsplit(".", 1)[-1]: r.outcome for r in result.results} == {"test_doc": F, "test_ok": P, "test_skip": S}
    assert "1 != 2" in next(r for r in result.results if r.outcome == F).message


def test_a_printed_ok_cannot_hide_a_failure(code):
    write(code, test_a_dot_py="import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        print('\\nok')\n        self.fail('no')\n")
    suite = Suite(key="u", tool="unittest", folder=".", command=[sys.executable, "-m", "unittest", "discover", "-v"], shown="x")
    assert not [r for r in execute(code, [suite])[0].results if r.outcome == P]
    faked = "test_x (a.T.test_x) ... \nok\n\n" + "-" * 70 + "\nRan 1 test in 0.1s\n\nFAILED (failures=1)\n"
    assert result_readers.read_unittest(faked) == []


def test_no_results_is_never_a_success(code):
    result = execute(code, [script("print('all tests passed')")])[0]
    assert result.state == RunState.BROKEN and result.results == [] and not result.clean and "without reporting" in result.problem
    missing = execute(code, [Suite(key="k", tool="pytest", folder=".", command=["no-such-program-x"], shown="x")])[0]
    assert missing.state == RunState.BROKEN and "could not be started" in missing.problem


def test_time_limit_also_ends_child_processes(code):
    child = code / "child.txt"
    inner = f"import time,pathlib\nwhile True:\n    pathlib.Path({str(child)!r}).write_text(str(time.time())); time.sleep(0.1)"
    result = execute(code, [script(f"import subprocess,sys; subprocess.run([sys.executable, '-c', {inner!r}])")], limit=2)[0]
    assert result.state == RunState.TIMED_OUT and "minutes" in result.problem
    last = child.read_text()
    time.sleep(0.6)
    assert child.read_text() == last


def test_stop_ends_the_current_and_skips_the_next(code):
    job = Job(code, [script("import time; time.sleep(60)"), script("print(1)")], lambda r: None)
    job.thread.start()
    time.sleep(0.5)
    job.stop()
    job.thread.join(30)
    assert [r.state for r in job.runs] == [RunState.STOPPED, RunState.STOPPED]


def test_private_values_stay_away_from_tests_and_logs(code, monkeypatch):
    monkeypatch.setenv("DEMO_API_KEY", "abc")
    monkeypatch.setenv("PTA_AI_PROVIDER", "x")
    monkeypatch.setenv("DATABASE", "postgres://user:s3cretpw@db/app")
    monkeypatch.setenv("HARMLESS", "yes")
    kept = clean_environment()
    assert "HARMLESS" in kept and "PATH" in {k.upper() for k in kept}
    assert not {"DEMO_API_KEY", "PTA_AI_PROVIDER", "DATABASE"} & kept.keys()
    result = execute(code, [script("print('password: hunter2!x')")])[0]
    assert "hunter2" not in result.log and "HIDDEN SECRET" in result.log


def test_result_keyboard_input_does_not_hang(code):
    assert execute(code, [script("input()")], limit=20)[0].state == RunState.BROKEN


# Reading results


def test_jest_format(tmp_path):
    data = {"testResults": [
        {"name": "a.js", "status": "failed", "assertionResults": [
            {"fullName": "x works", "status": "passed", "duration": 5}, {"fullName": "x fails", "status": "failed", "failureMessages": ["\x1b[31mError: no\x1b[0m\n at b"]}, {"fullName": "x todo", "status": "todo"}]},
        {"name": "b.js", "status": "failed", "message": "SyntaxError: bad", "assertionResults": []},
    ]}
    (tmp_path / "r").write_text(json.dumps(data))
    found = result_readers.read_jest(tmp_path / "r")
    assert [r.outcome for r in found] == [P, F, S, F] and found[1].message == "Error: no"


def test_playwright_format_counts_flaky_as_failed(tmp_path):
    def spec(title, status):
        return {"title": title, "file": "a.js", "tests": [{"status": status, "projectName": "chromium", "results": [{"duration": 1000}]}]}

    data = {"suites": [{"title": "a.js", "file": "a.js", "specs": [spec("one", "expected")], "suites": [{"title": "group", "specs": [spec("two", "flaky"), spec("three", "skipped"), spec("four", "unexpected")]}]}], "errors": [{"message": "no browser"}]}
    (tmp_path / "r").write_text(json.dumps(data))
    found = result_readers.read_playwright(tmp_path / "r")
    assert [(r.name, r.outcome) for r in found][:2] == [("one [chromium]", P), ("group two [chromium]", F)]
    assert [r.outcome for r in found[2:]] == [S, F, F]


def test_go_and_rust_output():
    lines = [{"Action": "output", "Package": "p", "Test": "TestB", "Output": "    a_test.go:5: wrong\n"}, {"Action": "pass", "Package": "p", "Test": "TestA", "Elapsed": 0.1}, {"Action": "fail", "Package": "p", "Test": "TestB"}, {"Action": "fail", "Package": "p"}, {"Action": "output", "Package": "q", "Output": "build failed\n"}, {"Action": "fail", "Package": "q"}]
    go = result_readers.read_go("\n".join(["noise", *map(json.dumps, lines)]))
    assert [(r.name, r.outcome) for r in go] == [("TestA", P), ("TestB", F), ("(the package could not be tested)", F)]
    rust = result_readers.read_cargo("test a::ok ... ok\ntest a::bad ... FAILED\ntest a::later ... ignored\n\nfailures:\n\n---- a::bad stdout ----\nthread 'a::bad' panicked at src/lib.rs:7:9:\nleft: 1\n\nfailures:\n    a::bad\n")
    assert [r.outcome for r in rust] == [P, F, S] and "src/lib.rs:7" in rust[1].details


# Linking results to documents


def suite_run(*results: tuple[str, Outcome], print_="now", state=RunState.FINISHED) -> Run:
    suite = Suite(key="s", tool="pytest", folder=".", command=[], shown="x")
    items = [Result(name=n, outcome=o, file="t.py") for n, o in results]
    return Run(suite=suite, state=state, started=datetime.now(UTC), results=items, fingerprint=print_, exit_code=0)


def status(results, test_id="TC-1", state=None, doc=DOC, **options):
    return check_tests(run(testing=doc), [suite_run(*results, **options)], state or TestingState(), "now")[test_id]


@pytest.mark.parametrize("name", ["test_tc_1", "tests.a.test_tc_01_valve", "TC-1: valve opens", "valve TC 001 opens", "x.TestValve.test_tc1[2]"])
def test_an_id_in_the_name_links_the_result(name):
    assert status([(name, P)]).status == TestStatus.PASS


@pytest.mark.parametrize("name", ["test_tc_11", "test_tc_1.2", "TC-10", "etc_1", "matc1", "test_valve_opens"])
def test_other_names_do_not_count(name):
    assert status([(name, P)]).status == TestStatus.NOT_IMPLEMENTED


def test_one_failure_or_skip_prevents_pass():
    assert status([("tc_1_a", P), ("tc_1_b", F)]).status == TestStatus.FAIL
    assert status([("tc_1_a", P), ("tc_1_b", S)]).status == TestStatus.NOT_RUN


def test_changed_files_and_broken_runs_do_not_prove_anything():
    old = status([("tc_1", P)], print_="before")
    assert old.status == TestStatus.NOT_RUN and "changed" in old.reason
    assert check_tests(run(testing=DOC), [suite_run(("tc_1", P), state=RunState.TIMED_OUT)], TestingState(), "now")["TC-1"].status == TestStatus.NOT_RUN
    assert status([("tc_1", F)], print_="before").status == TestStatus.FAIL  # a known failure stays visible


def test_similar_words_only_suggest_and_the_user_decides():
    found = status([("test_valve_opens", P)])
    assert found.status == TestStatus.NOT_IMPLEMENTED and found.suggestions == ["s|t.py|test_valve_opens"]
    linked = TestingState(links={"TC-1": ["s|t.py|test_valve_opens"]})
    assert status([("test_valve_opens", P)], state=linked).status == TestStatus.PASS
    assert status([("test_other", P)], state=linked).status == TestStatus.NOT_IMPLEMENTED  # the linked test is gone


def test_code_in_the_document_is_linked_by_its_exact_name():
    doc = "# T\n## Existing tests\n```python\ndef test_add():\n    pass\n```\n"
    test_id = run(testing=doc).tests[0].id
    assert status([("m.test_add", P)], test_id, doc=doc).status == TestStatus.PASS
    assert status([("m.test_add_more", P)], test_id, doc=doc).status == TestStatus.NOT_RUN


def test_own_ids_stay_with_their_test_when_the_document_changes():
    first, second = "# T\n## Unit tests\n- The valve opens quickly\n", "# T\n## Unit tests\n- A new test comes first\n- The valve opens quickly\n"
    assert run(testing=first).tests[0].id == run(testing=second).tests[1].id


def test_ready_only_when_everything_is_proven():
    analysis = run(testing=DOC)
    good = suite_run(("tc_1", P), ("tc_11", P))
    checked = check_tests(analysis, [good], TestingState(), "now")
    assert missing_for_ready(analysis, checked, [good], ["s"], "now") == []
    assert missing_for_ready(analysis, checked, [good], ["s", "other"], "now")
    assert missing_for_ready(analysis, checked, [good], ["s"], "later")
    partly = suite_run(("tc_1", P))
    assert "1 documented test" in missing_for_ready(analysis, check_tests(analysis, [partly], TestingState(), "now"), [partly], ["s"], "now")[0]
    assert missing_for_ready(run(architecture="# X"), {}, [], [], "now")


# Explanations


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("ModuleNotFoundError: No module named 'flask'", "flask"), ("Error: Cannot find module './x.js'", "./x.js"),
        ("SyntaxError: invalid syntax", "writing mistake"), ("connect ECONNREFUSED 127.0.0.1:5432", "did not answer"),
        ("AssertionError: assert 1 == 2", "differs"), ("KeyError: 'DATABASE_URL'", "DATABASE_URL"), ("strange words", "does not know"),
    ],
)
def test_explanations(tmp_path, text, title):
    found = explain(Result(name="t", outcome=F, message=text), tmp_path)
    assert title in found.title and found.meaning and found.next_step


# In the app


def connect(client, url, folder, trust="yes"):
    return client.post(f"{url}/testing/folder", data={"folder": str(folder), "trust": trust}, follow_redirects=False)


def wait(client, url):
    for _ in range(300):
        if not client.get(f"{url}/testing/status").json()["running"]:
            return
        time.sleep(0.1)
    raise AssertionError("the tests did not end")


def approvals(client, url):
    return list(dict.fromkeys(re.findall(r'name="approved" value="(\w+)"', client.get(f"{url}/testing").text)))


def test_complete_journey(client, project, code):  # noqa: F811
    write(code, test_a_dot_py="def test_tc_01_valve(): pass\ndef test_tc_02_format(): assert 1 == 2\n")
    assert "Connect a folder" in client.get(f"{project}/testing").text
    assert connect(client, project, code, trust="").status_code == 400
    assert connect(client, project, code).status_code == 303
    assert "FAIL</span>" not in client.get(f"{project}/testing").text  # connecting runs nothing
    assert client.get(f"{project}/testing").text.count("PASS</span>") == 0

    assert "changed" in client.post(f"{project}/testing/run", data={"approved": "0" * 24}).text
    client.post(f"{project}/testing/run", data={"approved": approvals(client, project)})
    wait(client, project)
    page = client.get(f"{project}/testing").text
    assert page.count('verdict PASS">PASS') == 1 and page.count('verdict FAIL">FAIL') == 1
    assert "Not ready yet" in page and "test_a.py, line 2" in page and "Ask your coding assistant to correct it" in page

    plan = {t["id"]: t for t in client.get(f"{project}/testing/plan").json()["tests"]}
    assert plan["TC-01"]["status"] == "PASS" and plan["TC-02"]["actual_results"][0]["outcome"] == "failed"
    report = client.get(f"{project}/report").text
    assert "### Test runs" in report and "not ready yet" in report and "### Failed: test\\_a.test\\_tc\\_02\\_format" in report

    write(code, test_a_dot_py="def test_tc_01_valve(): assert False\n")
    page = client.get(f"{project}/testing").text
    assert 'verdict PASS">PASS' not in page and "files have changed" in page


def test_the_command_is_checked_again_before_it_runs(client, project, code):  # noqa: F811
    write(code, test_a_dot_py="def test_a(): pass\n")
    connect(client, project, code)
    old = approvals(client, project)
    write(code, requirements_dot_txt="", tests__pyproject_dot_toml="")
    (code / "test_a.py").rename(code / "tests" / "test_a.py")
    (code / "requirements.txt").unlink()
    assert "has changed" in client.post(f"{project}/testing/run", data={"approved": old}).text
    assert not (config.OUTPUT_DIR / project.rsplit("/", 1)[1] / "runs").exists()


def test_people_can_only_confirm_what_only_people_can_check(client, project):  # noqa: F811
    for test_id in ("TC-01", "TC-07"):
        client.post(f"{project}/testing/manual", data={"test": test_id, "outcome": "passed", "note": "<b>looked</b> fine"})
    page = client.get(f"{project}/testing").text
    assert page.count('verdict PASS">PASS') == 1 and "You checked it yourself" in page and "<b>looked" not in page
    assert list(storage.load_testing(project.rsplit("/", 1)[1]).manual) == ["TC-07"]
    client.post(f"{project}/testing/manual", data={"test": "TC-07", "outcome": "remove"})
    assert 'verdict PASS">PASS' not in client.get(f"{project}/testing").text


def test_another_folder_removes_old_results(client, project, code):  # noqa: F811
    write(code, one__test_a_dot_py="def test_tc_01(): pass\n", two__test_a_dot_py="def test_x(): pass\n")
    connect(client, project, code / "one")
    client.post(f"{project}/testing/run", data={"approved": approvals(client, project)})
    wait(client, project)
    assert 'verdict PASS">PASS' in client.get(f"{project}/testing").text
    connect(client, project, code / "two")
    assert 'verdict PASS">PASS' not in client.get(f"{project}/testing").text


def test_prompt_values_are_filled_once(client, project, code):  # noqa: F811
    text = testing._fill("write_test.md", {"id": "{title}", "title": "T"})
    assert "ID: {title}" in text and "Test: T" in text


def test_unknown_project_is_not_found(client):
    for path in ("testing", "testing/plan"):
        assert client.get(f"/projects/{'a' * 16}/{path}").status_code == 404
    assert client.post(f"/projects/{'a' * 16}/testing/run").status_code == 404
