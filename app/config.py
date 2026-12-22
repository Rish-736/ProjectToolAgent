"""Application settings. Every value has a safe default, so the .env file is optional."""

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env_file(path: Path) -> None:
    """Read NAME=value lines. Values already set in the terminal win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


if "PYTEST_VERSION" not in os.environ:  # tests must not depend on a developer's own settings
    _load_env_file(ROOT / ".env")

PROMPTS_DIR = ROOT / "prompts"
PROMPT_FILE = PROMPTS_DIR / "project_context_extraction.md"
FRONTEND_DIR = ROOT / "frontend"

# True when the app runs as a public website on Vercel instead of on the user's own computer.
# Then it never runs tests, never uses an AI key, and shows nobody a list of projects.
HOSTED = os.environ.get("VERCEL") == "1"
KEEP_DAYS = 30

# On Vercel, only the temporary folder can be written to. Projects are kept by app/hosted.py there.
OUTPUT_DIR = Path(tempfile.gettempdir()) / "projecttoolagent" if HOSTED else Path(os.environ.get("PTA_OUTPUT_DIR") or ROOT / "output")

# Vercel accepts at most 4.5 MB in one upload, all files together.
MAX_UPLOAD_BYTES = 4_400_000 if HOSTED else 0
MAX_PDF_MB = 4 if HOSTED else 50
MAX_MD_MB = 1 if HOSTED else 5
MAX_PDF_PAGES = 200 if HOSTED else 600
# Rendering a page is slow, so only this many diagram pages are shown as pictures.
MAX_RENDERED_PAGES = 30

CONTEXT_FILENAME = "PROJECT_CONTEXT_FOR_PROJECTTOOLAGENT.md"
