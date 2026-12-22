"""Small text helpers shared by the analysis steps."""

import hashlib
import re

from app.models.document import Block, ParsedDocument
from app.models.project import Certainty

_STOP = set(
    "the a an and or of to in on for with by is are be as at it its this that from must shall should "
    "will can may system user users application app when if each every all any not no than into using "
    "use used test tests check verify ensure project module".split()
)
_PLACEHOLDER = re.compile(r"\b(?:TBD|TBC|TODO|to be (?:decided|determined|confirmed|defined)|not (?:yet )?decided|undecided)\b|\?\?\?", re.I)


def words(text: str) -> set[str]:
    found = re.findall(r"[a-z][a-z0-9]{2,}", text.lower())
    return {_stem(w) for w in found if w not in _STOP}


def _stem(word: str) -> str:
    for ending in ("ing", "ies", "ied", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


def section_matches(block: Block, pattern: re.Pattern[str]) -> bool:
    return any(pattern.search(p) for p in block.path)


def is_undecided(text: str) -> bool:
    return bool(_PLACEHOLDER.search(text)) or bool(re.search(r"\bUNKNOWN\b", text))


def stated_certainty(text: str) -> Certainty | None:
    """Labels that the context prompt asks for. Upper case only, so normal prose does not match."""
    # The first label is the status. "PROPOSED; exact version UNKNOWN" is a proposal.
    first = re.search(r"\b(?:UNKNOWN|ASSUMPTION|PROPOSED|CONFIRMED|IMPLEMENTED AND VERIFIED|ALREADY INSTALLED)\b", text)
    if first is None:
        return None
    named = {"UNKNOWN": Certainty.UNKNOWN, "ASSUMPTION": Certainty.ASSUMPTION, "PROPOSED": Certainty.PROPOSED}
    return named.get(first.group(), Certainty.DOCUMENTED)


def cell(block: Block, *names: str) -> str:
    """The value of the first column whose title contains one of the names."""
    for name in names:
        for column, value in block.cells.items():
            if re.search(rf"\b{name}\b", column, re.I):
                return value
    return ""


def shorten(text: str, limit: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def sentences(block: Block) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z])", block.flat) if s]


def by_kind(documents: list[ParsedDocument]) -> list[ParsedDocument]:
    order = {"architecture": 0, "testing": 1, "context": 2}
    return sorted(documents, key=lambda d: order[d.kind])


def stable_id(prefix: str, text: str, taken: set[str]) -> str:
    """An ID made from the text, so it stays with its test when other parts of a document change.

    With running numbers, an old result could end up at a different test after a new upload.
    """
    number = int(hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest(), 16) % 90_000 + 10_000
    while f"{prefix}{number}" in taken:
        number += 1
    taken.add(f"{prefix}{number}")
    return f"{prefix}{number}"
