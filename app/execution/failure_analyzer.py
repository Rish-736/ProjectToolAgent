"""Explains common errors in plain words. These are typical causes and not a proven diagnosis."""

import re
from pathlib import Path

from app.models.testing import Explanation, Result

_RULES: list[tuple[re.Pattern[str], str, str, str]] = [
    (re.compile(p, re.I if not cased else 0), title, meaning, step)
    for p, cased, title, meaning, step in [
        (r"No module named '?([\w.]+)'?|Cannot find (?:module|package) '([^']+)'|Failed to resolve import \"([^\"]+)\"", False, "Something to import was not found: {0}", "The code uses {0}, but it is not installed or its path is wrong.", "If {0} is a package, install it as described on the Setup page. If it is a file of your project, check its name and folder."),
        (r"fixture '(\w+)' not found", False, "The test helper {0} is missing", "A fixture is a prepared object that a test asks for by name. pytest does not know this one.", "Check the spelling, or install the pytest add-on that provides it."),
        (r"\b(?:SyntaxError|IndentationError|TabError)\b|Unexpected token|Transform failed|Parse failure", True, "The code has a writing mistake", "The file could not be read as code, so none of its tests ran.", "Look at the line named below and the line before it for a missing bracket, quote or comma."),
        (r"ECONNREFUSED|Connection ?refused|ConnectionRefusedError|could not connect to server", False, "A server or database did not answer", "The test tried to connect to a program that is not running or listens at another address.", "Start the server or database first, or let the test use a replacement for it."),
        (r"ENOTFOUND|getaddrinfo|Name or service not known|NameResolutionError", False, "An address on the network was not found", "The name of the server is wrong, or there is no internet connection.", "Check the address in your settings and your connection."),
        (r"\b(?:401|403)\b.*(?:unauthor|forbidden)|invalid api key|authentication failed", False, "A service refused the login", "A key or password is missing or wrong. The app removes private values before it runs tests.", "Let the test read its values from your project's own .env file, or use a replacement for the service."),
        (r"Executable doesn't exist at|playwright install", False, "The test browsers are not installed", "Playwright needs its own copies of the browsers.", "Run “npx playwright install” in the project folder."),
        (r"Timeout.{0,40}exceeded|timed out|TimeoutError", False, "The test waited too long", "Something it expected did not happen in time.", "Check whether the awaited action really happens. Raise the limit only if the action is slow for a good reason."),
        (r"KeyError: (.+)", True, "A setting or value is missing: {0}", "The code asked for {0}, and it does not exist. Often this is a missing setting.", "Check whether {0} has to be in your .env file or in the test's data."),
        (r"FileNotFoundError|ENOENT|No such file or directory", False, "A file was not found", "The code opened a file that is not there. Tests start in the project folder, which may differ from how you start the program.", "Check the path. Build it from the location of the code file, not from the current folder."),
        (r"PermissionError|EACCES|EPERM", False, "Access was denied", "The code may not read or write this file, or another program has it open.", "Close programs that use the file, or let the test use a temporary folder."),
        (r"\b(?:AssertionError|AssertionFailedError)\b|^E?\s*assert |expect\(.*\)\.|\bpanicked at\b|toBe|toEqual|Expected", True, "The result differs from what the test expects", "The code ran, but its result is not the expected one. Either the code or the expectation is wrong.", "Compare the two values in the details. Decide with your documents which one is right, and correct that side."),
        (r"\b(?:AttributeError|TypeError|ReferenceError|NameError)\b", True, "The code uses something that does not exist or has another type", "A name is misspelled, or a value is empty or of another kind than expected.", "Look at the line named below and check where the value comes from."),
    ]
]
_PLACES = re.compile(r'File "([^"]+)", line (\d+)|((?:[A-Za-z]:)?[^\s:()\'"<>|]+\.\w{1,4}):(\d+)(?::\d+)?')


def _place(text: str, root: Path) -> str:
    """The deepest line that belongs to the project and not to an installed package."""
    found = ""
    for a, a_line, b, b_line in _PLACES.findall(text):
        raw, line = (a or b).removeprefix("file:///"), a_line or b_line
        if re.search(r"node_modules|site-packages|node:|[\\/]lib[\\/]python", raw, re.I):
            continue
        try:
            path = Path(raw)
            path = (path if path.is_absolute() else root / path).resolve()
            if path.is_file():
                found = f"{path.relative_to(root).as_posix()}, line {line}"
        except (ValueError, OSError):
            continue
    return found


def explain(result: Result, root: Path) -> Explanation:
    text = f"{result.message}\n{result.details}"
    place = _place(text, root)
    for pattern, title, meaning, step in _RULES:
        if match := pattern.search(text):
            word = next((g for g in match.groups() if g), "").strip()[:80]
            return Explanation(title=title.format(word), meaning=meaning.format(word), next_step=step.format(word), place=place)
    return Explanation(
        title="The test failed for a reason the app does not know",
        meaning="The details contain the message of the test tool.",
        next_step="Read the last lines of the details first. They usually name the cause.",
        place=place,
    )
