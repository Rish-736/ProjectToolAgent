"""Finds technologies using a catalogue, plus unfamiliar names listed in technology tables."""

import json
import re
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

from app.analysis.text import cell, is_undecided, section_matches, sentences, shorten, stated_certainty
from app.models.document import Block, BlockKind, ParsedDocument, SourceRef
from app.models.project import Certainty, Technology

_STACK_SECTION = re.compile(r"\btechnolog|\btech stack|\bstack\b|\bdependenc|\blibrar|\bframeworks?\b|\btoolchain", re.I)
_VERSION = r"\s*(?:\(?\s*(?:v|version|>=|==|~=|\^)?\s*(\d+(?:\.\d+){0,3})(?:\.x|\+)?)(?![\w.]*\d)(?!\s*(?:[GMK]i?B|ms|%|users?|seconds?|minutes?|bits?|-bit|MHz|GHz|V\b|A\b|mm|x\b))"
_NEGATED_BEFORE = re.compile(
    r"\b(?:not (?:use|using|be used|require|need|rely on)|do(?:es)? not (?:use|need|require)|never use|avoid(?:ing)?|"
    r"without|instead of|rather than|replac(?:e|es|ed|ing)|migrat\w+ (?:away )?from|no longer us\w+|ruled out|rejected)\s+(?:\w+\s+){0,2}$",
    re.I,
)
_NEGATED_AFTER = re.compile(r"^\s*(?:\w+\s+){0,2}(?:was|is|were|are|has been|will)\s+(?:not (?:be )?used|rejected|ruled out|replaced|dropped|removed)", re.I)
_TENTATIVE = re.compile(
    r"\b(?:may|might|could|consider\w*|possibly|perhaps|optional(?:ly)?|e\.g\.|for example|such as|alternativ\w+|"
    r"proposed|under evaluation|potentially|either|candidates?|in the future|later version)\b",
    re.I,
)


# What a person has done before is not what the project is built with.
_PERSONAL_COLUMN = re.compile(r"^(?:work |prior |past )?experience\b|\bresume emphasis\b|^skills?\b", re.I)
_PERSONAL_SECTION = re.compile(r"\b(?:candidate|applicant|personal) (?:profile|background|experience|skills)|\bwork experience\b|\babout me\b", re.I)


def _is_personal(block: Block) -> bool:
    return any(_PERSONAL_COLUMN.search(c) for c in block.cells) or section_matches(block, _PERSONAL_SECTION)


class CatalogueEntry(BaseModel):
    name: str
    category: str
    aliases: list[str] = Field(default_factory=list)
    ambiguous: bool = False
    """The name is also a common word, so it only counts in a technology section or with a version."""


@lru_cache
def catalogue() -> list[tuple[CatalogueEntry, re.Pattern[str]]]:
    raw = json.loads((Path(__file__).parent / "technologies.json").read_text(encoding="utf-8"))
    result = []
    for category, items in raw.items():
        for item in items:
            entry = CatalogueEntry(category=category, **(item if isinstance(item, dict) else {"name": item}))
            names = sorted([entry.name, *entry.aliases], key=len, reverse=True)
            body = "|".join(re.escape(n) for n in names)
            flags = 0 if entry.ambiguous else re.I
            pattern = re.compile(rf"(?<![\w.#/@-])(?:{body})(?![\w#]|\+\+|-\w|\.\w|/\w)(?:{_VERSION})?", flags)
            result.append((entry, pattern))
    return result


class Mention(BaseModel):
    name: str
    category: str
    version: str
    certainty: Certainty
    ruled_out: bool
    recognized: bool
    quote: str
    source: SourceRef


def _mention(entry: CatalogueEntry, match: re.Match[str], sentence: str, block: Block, source: SourceRef) -> Mention | None:
    version = match.group(1) or ""
    if len(entry.name) == 1 and re.search(r"(?:^|[.;]\s)$", sentence[: match.start()]) and re.match(r"[.):]", sentence[match.end() :]):
        return None  # "C. Third point" is a list letter, not the C language
    in_stack = section_matches(block, _STACK_SECTION)
    if entry.ambiguous and not in_stack and not version:
        around = sentence[max(0, match.start() - 25) : match.start()] + "§" + sentence[match.end() : match.end() + 20]
        if not re.search(r"(?:written in|using|built (?:in|with)|implemented in|language:?)\s*§|§\s*(?:language|framework|backend|compiler)", around, re.I):
            return None
    before, after = sentence[: match.start()], sentence[match.end() :]
    ruled_out = bool(_NEGATED_BEFORE.search(before) or _NEGATED_AFTER.search(after))
    certainty = stated_certainty(block.text)
    if certainty is None:
        certainty = Certainty.PROPOSED if _TENTATIVE.search(sentence) else Certainty.DOCUMENTED
    return Mention(
        name=entry.name,
        category=entry.category,
        version=version,
        certainty=certainty,
        ruled_out=ruled_out,
        recognized=True,
        quote=shorten(sentence, 220),
        source=source,
    )


def _unfamiliar(block: Block, source: SourceRef) -> Mention | None:
    """A technology table row or 'Label: name' line whose name is not in the catalogue."""
    if not section_matches(block, _STACK_SECTION) or re.search(r"\bcapability\b", " ".join(block.cells.values()), re.I):
        return None  # "a way to create documents" is a wish, not a technology
    if block.kind == BlockKind.TABLE_ROW:
        name = cell(block, "technology", "tool", "package", "library", "framework", "name", "choice", "selection")
        category = cell(block, "category", "type", "layer", "purpose", "area", "component", "role")
    else:
        match = re.fullmatch(r"([A-Z][\w /&-]{2,30}):\s+([^\n]{2,40})", block.text.strip()) if block.kind == BlockKind.LIST_ITEM else None
        if not match:
            return None
        category, name = match.groups()
    name = name.strip(" .")
    if not name or len(name) > 60 or is_undecided(name) or name.lower() in ("none", "n/a", "-"):
        return None
    return Mention(
        name=name,
        category=shorten(category, 40) or "Other",
        version=cell(block, "version"),
        certainty=stated_certainty(block.text) or Certainty.DOCUMENTED,
        ruled_out=False,
        recognized=False,
        quote=shorten(block.flat, 220),
        source=source,
    )


def find_mentions(documents: list[ParsedDocument]) -> list[Mention]:
    mentions: list[Mention] = []
    for doc in documents:
        for block in doc.blocks:
            if block.kind == BlockKind.CODE or _is_personal(block):
                continue
            source = doc.ref(block)
            found: list[Mention] = []
            rows = [block.flat] if block.kind == BlockKind.TABLE_ROW else sentences(block)
            for sentence in rows:
                taken: list[tuple[int, int]] = []
                hits = [(m, e) for e, p in catalogue() for m in p.finditer(sentence)]
                # Longest name first, so "React Native" does not also count as "React".
                for match, entry in sorted(hits, key=lambda h: h[0].start() - h[0].end()):
                    if any(match.start() < end and start < match.end() for start, end in taken):
                        continue
                    if mention := _mention(entry, match, sentence, block, source):
                        taken.append(match.span())
                        found.append(mention)
            if block.kind == BlockKind.TABLE_ROW and len(found) == 1 and not found[0].version:
                version = re.search(r"\d+(?:\.\d+)*", cell(block, "version"))
                found[0].version = version.group() if version else ""
            if not found and (extra := _unfamiliar(block, source)):
                found.append(extra)
            mentions += found
    return mentions


def merge_mentions(mentions: list[Mention]) -> list[Technology]:
    rank = {Certainty.DOCUMENTED: 0, Certainty.INFERRED: 1, Certainty.PROPOSED: 2, Certainty.ASSUMPTION: 3, Certainty.UNKNOWN: 4}
    groups: dict[str, list[Mention]] = {}
    for mention in mentions:
        groups.setdefault(mention.name.lower(), []).append(mention)
    result = []
    for group in groups.values():
        best = min(group, key=lambda m: (m.ruled_out, rank[m.certainty], not m.version))
        sources: list[SourceRef] = []
        for mention in group:
            if mention.source not in sources:
                sources.append(mention.source)
        result.append(
            Technology(
                name=best.name,
                category=best.category,
                version=best.version or next((m.version for m in group if m.version and not m.ruled_out), ""),
                certainty=best.certainty,
                # "Not used" wins only when nothing says it is used. A disagreement between
                # documents is reported as a conflict instead.
                ruled_out=all(m.ruled_out for m in group),
                installed=any("ALREADY INSTALLED" in m.quote for m in group),
                recognized=best.recognized,
                quote=best.quote,
                sources=sources,
            )
        )
    return sorted(result, key=lambda t: (t.category, t.name.lower()))
