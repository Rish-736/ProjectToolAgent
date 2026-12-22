"""Hides passwords and keys before a document is analyzed, saved or shown.

This catches common formats only. It is a safety net, not a guarantee, and the interface says so.
"""

import re

from app.models.document import ParsedDocument

HIDDEN = "[HIDDEN SECRET]"

_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\b(?:sk|pk|rk)[-_](?:live|test|ant|proj)?[-_]?[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{30,}"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}"),
]
_URL_PASSWORD = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s:/@]+:)([^\s@/]+)(@)", re.I)
_ASSIGNMENT = re.compile(
    r"((?:password|passwd|pwd|secret|token|api[ _-]?key|access[ _-]?key|client[ _-]?secret)"
    r"[\"']?\s*(?:=|:|\bis\b)\s*[\"'`]?)([^\s\"'`,;|]{6,})",
    re.I,
)


def _assignment(match: re.Match[str]) -> str:
    value = match.group(2)
    # "Password: required" is a sentence, not a password. Real secrets mix in digits or symbols.
    looks_secret = re.search(r"\d", value) or re.search(r"[!@#$%^&*+/=]", value)
    placeholder = re.match(r"[<{$\[]|your|example|xxx", value, re.I)
    return match.group(1) + HIDDEN if looks_secret and not placeholder else match.group(0)


def redact(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(HIDDEN, text)
    text = _URL_PASSWORD.sub(rf"\1{HIDDEN}\3", text)
    return _ASSIGNMENT.sub(_assignment, text)


def _redact_cells(cells: dict[str, str]) -> dict[str, str]:
    """A secret may be named by its column ("Password") or by the cell before it."""
    result: dict[str, str] = {}
    before = ""
    for column, value in cells.items():
        named = any(redact(f"{name}: {value}") != f"{name}: {value}" for name in (column, before) if name)
        result[redact(column)] = HIDDEN if named and redact(value) == value else redact(value)
        before = value
    return result


def redact_document(document: ParsedDocument) -> ParsedDocument:
    found = False
    for block in document.blocks:
        before = (block.text, block.cells, block.path)
        if block.cells:
            block.cells = _redact_cells(block.cells)
            block.text = " | ".join(c for c in block.cells.values() if c)
        else:
            block.text = redact(block.text)
        block.path = [redact(p) for p in block.path]
        found |= before != (block.text, block.cells, block.path)
    document.title = redact(document.title)
    if found:
        document.warnings.append(
            "Something that looks like a password or key was found and hidden. It is not saved or "
            "shown. Remove it from the original file, and replace that password or key if the "
            "file was shared with anyone."
        )
    return document
