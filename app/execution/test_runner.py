"""Runs approved test commands.

This is not a sandbox: a test can do whatever the user can do. The protections are that the app builds
every command itself, the user sees and approves it, no shell is involved, nothing is downloaded,
private values are kept away from it, and it ends after a time limit.
"""

import atexit
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from app.execution.repository_inspector import fingerprint
from app.execution.result_readers import plain, read_results
from app.ingestion.redaction import redact
from app.models.testing import Run, RunState, Suite

log = logging.getLogger(__name__)
TIME_LIMIT_SECONDS = 900
_MAX_LOG_BYTES = 30 * 1024 * 1024
_KEEP_LOG = 60_000
_PRIVATE = re.compile(r"key|token|secret|passw|credential|private|auth|session|cookie", re.I)
_OWN = re.compile(r"^(?:PTA_|PYTEST_|VIRTUAL_ENV$|PYTHONPATH$|PYTHONHOME$|NODE_OPTIONS$)")


def clean_environment() -> dict[str, str]:
    """The user's environment without private values and without settings of this app."""
    kept = {k: v for k, v in os.environ.items() if not _PRIVATE.search(k) and not _OWN.search(k) and redact(v) == v}
    # CI makes test tools print plain text, run once and never wait for a key press.
    return kept | {"CI": "1", "NO_COLOR": "1", "FORCE_COLOR": "0", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def _with_result_file(suite: Suite, file: Path) -> tuple[list[str], dict[str, str]]:
    extra: list[str] = []
    environment: dict[str, str] = {}
    if suite.tool == "pytest":
        extra = [f"--junitxml={file}", "-o", "junit_family=xunit1"]
    elif suite.tool == "Vitest":
        extra = ["--reporter=default", "--reporter=json", f"--outputFile.json={file}"]
    elif suite.tool == "Jest":
        extra = ["--json", f"--outputFile={file}"]
    elif suite.tool == "Playwright":
        extra = ["--reporter=json"]
        environment = {"PLAYWRIGHT_JSON_OUTPUT_FILE": str(file), "PLAYWRIGHT_JSON_OUTPUT_NAME": str(file)}
    elif suite.tool == "Node.js test runner":
        extra = ["--test-reporter=spec", "--test-reporter-destination=stdout", "--test-reporter=junit", f"--test-reporter-destination={file}"]
    return [*suite.command, *extra], environment


def _end(process: subprocess.Popen[bytes]) -> None:
    """End the process and everything it started."""
    if process.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            # The full path, so that a program of the same name in another folder cannot be started instead.
            taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
            subprocess.run([str(taskkill), "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=20, check=False)
        else:
            os.killpg(process.pid, 9)
        process.wait(10)
    except (OSError, subprocess.TimeoutExpired):
        process.kill()


class Job:
    """One or more approved commands that run one after the other."""

    def __init__(self, root: Path, suites: list[Suite], save: Callable[[Run], None], time_limit: float = TIME_LIMIT_SECONDS) -> None:
        self.root, self.save, self.time_limit = root, save, time_limit
        self.runs = [Run(suite=s, started=datetime.now(UTC)) for s in suites]
        self._stop = threading.Event()
        self._process: subprocess.Popen[bytes] | None = None
        self._log: Path | None = None
        self.thread = threading.Thread(target=self._work, daemon=True)

    @property
    def active(self) -> bool:
        return self.thread.is_alive()

    def stop(self) -> None:
        self._stop.set()

    def tail(self) -> str:
        path = self._log
        try:
            return redact(plain(path.read_bytes()[-4000:].decode("utf-8", errors="replace"))) if path else ""
        except OSError:
            return ""

    def _work(self) -> None:
        for run in self.runs:
            if self._stop.is_set():
                run.state = RunState.STOPPED
                run.problem = "You stopped it before it started."
            else:
                try:
                    self._run(run)
                except Exception:
                    log.exception("The test command could not be handled")
                    run.state = RunState.BROKEN
                    run.problem = "Something went wrong while running this command. The details are in the window where you started the app."
            self.save(run)

    def _run(self, run: Run) -> None:
        folder = (self.root / run.suite.folder).resolve()
        run.fingerprint = fingerprint(self.root)
        run.started, run.state = datetime.now(UTC), RunState.RUNNING
        begin = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="pta-", ignore_cleanup_errors=True) as temp:
            result_file, log_file = Path(temp) / "results", Path(temp) / "log.txt"
            command, extra = _with_result_file(run.suite, result_file)
            options: dict[str, object] = (
                {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
                if sys.platform == "win32" else {"start_new_session": True}
            )
            ending = RunState.FINISHED
            # A file instead of a pipe: a forgotten child process cannot keep it open and block the app.
            with log_file.open("wb") as output:
                try:
                    process = subprocess.Popen(  # noqa: S603  (built by the app, approved by the user, no shell)
                        command, cwd=folder, env=clean_environment() | extra, stdin=subprocess.DEVNULL,
                        stdout=output, stderr=subprocess.STDOUT, **options,  # type: ignore[call-overload]
                    )
                except OSError as exc:
                    log.warning("Could not start %s: %s", run.suite.tool, exc)
                    run.state, run.problem = RunState.BROKEN, "The program could not be started. Check that it is installed."
                    return
                self._process, self._log = process, log_file
                while process.poll() is None:
                    if self._stop.is_set():
                        ending = RunState.STOPPED
                    elif time.monotonic() - begin > self.time_limit:
                        ending = RunState.TIMED_OUT
                    elif log_file.stat().st_size > _MAX_LOG_BYTES:
                        ending, run.problem = RunState.BROKEN, "It wrote far too much text, so it was stopped."
                    if ending != RunState.FINISHED:
                        _end(process)
                        break
                    time.sleep(0.1)
            self._process = self._log = None
            text = plain(log_file.read_bytes().decode("utf-8", errors="replace"))
            run.seconds, run.exit_code = round(time.monotonic() - begin, 1), process.returncode
            run.log = redact(text if len(text) <= _KEEP_LOG else f"{text[:_KEEP_LOG // 3]}\n[... shortened ...]\n{text[-_KEEP_LOG * 2 // 3:]}")
            if ending != RunState.FINISHED:
                run.state = ending
                run.problem = run.problem or (
                    f"It did not finish within {round(self.time_limit / 60)} minutes. A test may be waiting for something."
                    if ending == RunState.TIMED_OUT else "You stopped it, so there are no results."
                )
                return
            try:
                run.results = read_results(run.suite.tool, result_file, text)
            except (ValueError, KeyError, TypeError, AttributeError, ET.ParseError) as exc:
                log.warning("Unreadable result of %s: %s", run.suite.tool, exc)
            for result in run.results:
                result.message, result.details, result.name = redact(result.message), redact(result.details), redact(result.name)
                result.file = _inside(result.file, self.root, folder)
            run.state = RunState.FINISHED if run.results else RunState.BROKEN
            if not run.results:
                run.problem = "The command ended without reporting any test. The output below usually says why."
            elif run.exit_code and not run.count("failed"):
                run.problem = "No single test failed, but the command itself ended with an error. The output below says why."


def _inside(file: str, root: Path, folder: Path) -> str:
    if not file:
        return ""
    try:
        path = Path(file.removeprefix("file:///"))
        return (path if path.is_absolute() else folder / path).resolve().relative_to(root).as_posix()
    except (ValueError, OSError):
        return file


_jobs: dict[str, Job] = {}
_lock = threading.Lock()


def start(project_id: str, root: Path, suites: list[Suite], save: Callable[[Run], None]) -> bool:
    """False when tests of this project are already running."""
    with _lock:
        if (job := _jobs.get(project_id)) and job.active:
            return False
        _jobs[project_id] = Job(root, suites, save)
        _jobs[project_id].thread.start()
        return True


def current(project_id: str) -> Job | None:
    job = _jobs.get(project_id)
    return job if job and job.active else None


@atexit.register
def _end_all() -> None:
    for job in _jobs.values():
        job.stop()
        if job._process is not None:
            _end(job._process)
