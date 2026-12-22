"""Finds requirements and keeps the document's own IDs wherever it has them."""

import re
from difflib import SequenceMatcher

from app.analysis.text import cell, is_undecided, section_matches, sentences, stated_certainty
from app.models.document import Block, BlockKind, DocKind, ParsedDocument
from app.models.project import Certainty, Requirement

REQ_ID = re.compile(r"\b((?:N?FR|REQ|SRS|SYS|UR|SR|PR|HR|IR|CON|NFREQ|FREQ|R)[-_ ]?\d{1,4}(?:\.\d{1,3})*)\b")
_LEADING_ID = re.compile(rf"^\W*{REQ_ID.pattern}\W*[:.\-–—)\]|]*\s*(.*)$", re.S)
_SECTION = re.compile(r"\brequirements?\b|\bfeatures?\b|\bconstraints?\b|\blimitations?\b|\buser stor(?:y|ies)\b", re.I)
_NOT_SECTION = re.compile(r"\btest|\bvalidation|\btooling|\bmissing|\bhardware\b|\bsoftware requirements?\b|\benvironment", re.I)
_NONFUNCTIONAL = re.compile(r"non[- ]?functional|quality attribute|performance|security|reliab|scalab|latency|maintainab", re.I)
_CONSTRAINT = re.compile(r"constraint|limitation", re.I)
_NF_WORDS = re.compile(
    r"\b(?:latency|throughput|uptime|availability|encrypt\w*|scal(?:e|able|ability)|concurrent|"
    r"response time|memory usage|power consumption|within \d+(?:\.\d+)?\s*(?:ms|s|sec\w*|milli\w*|minutes?))\b",
    re.I,
)
_STRONG = re.compile(r"\b(?:shall|must|is required to|are required to)\b", re.I)
_WEAK = re.compile(r"\b(?:should|needs? to)\b", re.I)
_PRIORITY = re.compile(r"\b(critical|high|medium|low|must|should|could|p[0-3])\b", re.I)


def normalize_id(raw: str) -> str:
    return re.sub(r"[_ ]", "-", raw.upper()) if re.search(r"[-_ ]", raw) else raw.upper()


def id_key(raw: str) -> str:
    """FR-1, FR_01 and FR 1 are the same requirement."""
    return re.sub(r"(?<![\d.])0+(?=\d)", "", re.sub(r"[-_ ]", "", raw.upper()))


def _kind(block: Block, req_id: str, text: str) -> str:
    if req_id.upper().startswith("NFR"):
        return "non-functional"
    if req_id.upper().startswith("FR"):
        return "functional"
    if req_id.upper().startswith("CON") or section_matches(block, _CONSTRAINT):
        return "constraint"
    if section_matches(block, _NONFUNCTIONAL) or _NF_WORDS.search(text):
        return "non-functional"
    return "functional"


def _candidates(doc: ParsedDocument, block: Block) -> list[tuple[str, str, str, Certainty]]:
    """Return (id, text, priority, certainty) for each requirement in a block."""
    in_section = section_matches(block, _SECTION) and not any(
        _NOT_SECTION.search(p) for p in block.path[-2:]
    )
    base = stated_certainty(block.text) or Certainty.DOCUMENTED

    if block.kind == BlockKind.TABLE_ROW:
        raw_id = next((m.group(1) for v in block.cells.values() if (m := REQ_ID.fullmatch(v.strip()))), "")
        text = cell(block, "description", "requirement", "feature", "statement", "constraint", "details")
        if text == raw_id or not text:
            others = [v for v in block.cells.values() if v != raw_id]
            text = max(others, key=len, default="")
        first_column = next(iter(block.cells.values()), "")
        if (raw_id and first_column == raw_id) or (in_section and text):
            return [(raw_id, text, cell(block, "priority", "importance"), base)]
        return []

    if block.kind == BlockKind.HEADING:
        match = _LEADING_ID.match(block.flat)
        return [(match.group(1), match.group(2), "", base)] if match and match.group(2) else []

    if block.kind == BlockKind.CODE:
        return []

    match = _LEADING_ID.match(block.flat)
    if match and match.group(2):
        return [(match.group(1), match.group(2), "", base)]
    if in_section and block.kind == BlockKind.LIST_ITEM and len(block.flat.split()) >= 3:
        return [("", block.flat, "", base)]

    found = []
    for sentence in sentences(block):
        if len(sentence.split()) < 4 or sentence.endswith(("?", ":")):
            continue  # a question, or a lead-in whose list items are handled by the caller
        if _STRONG.search(sentence):
            found.append(("", sentence, "", base))
        elif _WEAK.search(sentence):
            weak = Certainty.INFERRED if base == Certainty.DOCUMENTED else base
            found.append(("", sentence, "", weak))
    return found


def _lead_in(block: Block) -> str:
    """'The app must support:' gives meaning to the list below it."""
    last = (sentences(block) or [""])[-1]
    is_lead = block.kind == BlockKind.PARAGRAPH and last.endswith(":") and (_STRONG.search(last) or _WEAK.search(last))
    return last if is_lead else ""


def _priority(raw: str, text: str) -> str:
    match = _PRIORITY.search(raw)
    if match:
        return match.group(1).lower()
    if _STRONG.search(text):
        return "must"
    return "should" if _WEAK.search(text) else ""


_FILLER = {"the", "a", "an", "shall", "must", "should", "will"}


def same_text(a: str, b: str) -> bool:
    """The same words in nearly the same order.

    Strict on purpose. "Clear error messages" and "clear status messages" look alike but are two
    requirements, and merging them would silently lose one.
    """
    first, second = (
        [w for w in re.findall(r"\w+(?:\.\d+)?", text.lower()) if w not in _FILLER] for text in (a, b)
    )
    return set(first) == set(second) and SequenceMatcher(None, first, second).ratio() >= 0.8


def extract_requirements(documents: list[ParsedDocument]) -> tuple[list[Requirement], list[Requirement]]:
    """Return the merged list, and every version that was found before merging.

    The second list is what conflict detection compares.
    """
    merged: list[Requirement] = []
    versions: list[Requirement] = []
    for doc in documents:
        if doc.kind == DocKind.TESTING:
            continue  # it says how to check requirements, and its "must" sentences are test results
        lead = ""
        inside: list[str] = []  # path of a heading such as "FR-1: Login", whose body only adds details
        for block in doc.blocks:
            if inside and block.path[: len(inside)] == inside and block.kind != BlockKind.TABLE_ROW:
                if not _LEADING_ID.match(block.flat):
                    continue
            else:
                inside = []
            candidates = _candidates(doc, block)
            if block.kind == BlockKind.LIST_ITEM:
                if lead and not (candidates and candidates[0][0]) and not block.flat.endswith("?"):
                    sure = Certainty.DOCUMENTED if _STRONG.search(lead) else Certainty.INFERRED
                    candidates = [("", f"{lead} {block.flat}", "", stated_certainty(block.text) or sure)]
            else:
                lead = _lead_in(block)
            for raw_id, text, priority, certainty in candidates:
                text = text.strip(" -–—:|")
                if len(text) < 6 or (is_undecided(text) and len(text.split()) < 4):
                    continue
                if block.kind == BlockKind.HEADING:
                    inside = [*block.path, block.text]
                item = Requirement(
                    id=normalize_id(raw_id) if raw_id else "",
                    id_from_document=bool(raw_id),
                    text=text,
                    kind=_kind(block, raw_id, text),
                    priority=_priority(priority, text),
                    certainty=certainty,
                    sources=[doc.ref(block)],
                )
                versions.append(item)
                twin = next(
                    (
                        m
                        for m in merged
                        if (item.id and m.id and id_key(m.id) == id_key(item.id))
                        or (not (item.id and m.id) and same_text(m.text, item.text))
                    ),
                    None,
                )
                if twin is None:
                    merged.append(item.model_copy(deep=True))
                    continue
                twin.sources += item.sources
                if item.id and not twin.id:
                    twin.id, twin.id_from_document = item.id, True
                if item.certainty == Certainty.DOCUMENTED:
                    twin.certainty = Certainty.DOCUMENTED
                twin.priority = twin.priority or item.priority

    number = 0
    for item in merged:
        if not item.id:
            number += 1
            item.id = f"AUTO-{number:03d}"
    return merged, versions
