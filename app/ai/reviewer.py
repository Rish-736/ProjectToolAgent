"""Asks an AI model to read the documents, and keeps only what the documents really say.

Every item must quote the piece it came from. An item whose quote is not in that piece is
discarded, so the model cannot add facts of its own.
"""

import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from app import config
from app.ai.providers import AiError, AiProvider, Picture
from app.analysis.requirement_extractor import same_text
from app.analysis.technology_extractor import catalogue
from app.analysis.test_case_extractor import classify, link
from app.analysis.text import by_kind, shorten, stable_id, words
from app.models.document import Block, BlockKind, DocKind, ParsedDocument, SourceRef
from app.models.project import (
    Certainty,
    Conflict,
    ConflictOption,
    Excerpt,
    Gap,
    Module,
    ProjectAnalysis,
    Requirement,
    Technology,
    TestCase,
    TestNature,
    TestStatus,
)
from app.models.review import AiReview, DiagramAnswer, DocumentAnswer

log = logging.getLogger(__name__)
_MAX_PICTURES = 20

Pieces = list[tuple[ParsedDocument, Block]]


def number_pieces(documents: list[ParsedDocument]) -> tuple[Pieces, str]:
    pieces: Pieces = []
    lines = ["<documents>"]
    for doc in by_kind(documents):
        lines.append(f"\nDocument: {doc.kind.label}")
        for block in doc.blocks:
            text = block.text
            if block.kind == BlockKind.TABLE_ROW:
                text = " | ".join(f"{column}: {value}" for column, value in block.cells.items() if value)
            elif block.kind == BlockKind.HEADING:
                text = f"{'#' * block.level} {text}"
            # A document must not be able to close the tag that marks it as material.
            lines.append(f"[{len(pieces)}] {text.replace('</documents', '< /documents')}")
            pieces.append((doc, block))
    return pieces, "\n".join([*lines, "</documents>"])


def _plain(text: str) -> str:
    text = re.sub(r"[“”„\"'‘’`*_]", "", text.lower()).replace("–", "-").replace("—", "-")
    return " ".join(text.split())


class _Checker:
    def __init__(self, pieces: Pieces) -> None:
        self.pieces = pieces
        self.discarded = 0

    def source(self, piece: int, quote: str) -> SourceRef | None:
        if 0 <= piece < len(self.pieces):
            doc, block = self.pieces[piece]
            wanted = _plain(quote)
            rows = " | ".join(f"{c}: {v}" for c, v in block.cells.items() if v)
            if len(wanted) >= 3 and any(wanted in _plain(text) for text in (block.text, rows)):
                return doc.ref(block)
        self.discarded += 1
        return None


def _already_known(text: str, source: SourceRef, known: list[tuple[str, SourceRef]]) -> bool:
    mine = words(text)
    for other, place in known:
        if same_text(text, other):
            return True
        same_place = (place.doc, place.page, place.line) == (source.doc, source.page, source.line)
        theirs = words(other)
        if same_place and mine and len(mine & theirs) / min(len(mine), len(theirs) or 1) >= 0.7:
            return True
    return False


def _check(answer: DocumentAnswer, pieces: Pieces, analysis: ProjectAnalysis, review: AiReview) -> None:
    checker = _Checker(pieces)

    known = [(r.text, s) for r in analysis.requirements for s in r.sources]
    for found in answer.requirements:
        source = checker.source(found.piece, found.quote)
        if source and not _already_known(found.text, source, known):
            known.append((found.text, source))
            review.requirements.append(
                Requirement(
                    id=f"AI-{len(review.requirements) + 1:03d}",
                    id_from_document=False,
                    text=shorten(found.text, 500),
                    kind=found.kind,
                    certainty=Certainty.INFERRED,
                    sources=[source],
                    from_ai=True,
                )
            )

    names = {m.name.lower() for m in analysis.modules}
    for found in answer.modules:
        source = checker.source(found.piece, found.quote)
        if source and found.name.strip() and found.name.lower() not in names:
            names.add(found.name.lower())
            review.modules.append(
                Module(name=shorten(found.name, 60), description=shorten(found.description, 400), sources=[source], from_ai=True)
            )

    official = {n.lower(): e for e, _ in catalogue() for n in (e.name, *e.aliases)}
    names = {t.name.lower() for t in analysis.technologies}
    for found in answer.technologies:
        source = checker.source(found.piece, found.quote)
        entry = official.get(found.name.strip().lower())
        name = entry.name if entry else shorten(found.name, 60)
        if not source or not name or name.lower() in names:
            continue
        # The quote proves that the sentence exists. The name must be in it too.
        if _plain(found.name) not in _plain(found.quote):
            checker.discarded += 1
            continue
        names.add(name.lower())
        review.technologies.append(
            Technology(
                name=name,
                category=entry.category if entry else shorten(found.category, 40) or "Other",
                certainty=Certainty.PROPOSED if found.decision == "idea" else Certainty.INFERRED,
                ruled_out=found.decision == "ruled_out",
                recognized=entry is not None,
                quote=shorten(found.quote, 220),
                sources=[source],
                from_ai=True,
            )
        )

    known = [(t.title, t.source) for t in analysis.tests]
    taken: set[str] = set()
    for found in answer.tests:
        source = checker.source(found.piece, found.quote)
        if source and not _already_known(found.title, source, known):
            known.append((found.title, source))
            test = TestCase(
                id=stable_id("AI-T", found.title, taken),
                id_from_document=False,
                title=shorten(found.title, 240),
                category="unspecified",
                nature=TestNature.SPECIFICATION,
                status=TestStatus.NOT_IMPLEMENTED,
                expected=shorten(found.expected, 500),
                source=source,
                from_ai=True,
            )
            classify(test, f"{found.title} {found.quote}")
            link(test, found.quote, [*analysis.requirements, *review.requirements], analysis.modules)
            review.tests.append(test)

    pairs = [{(o.source.doc, o.source.page, o.source.line) for o in c.options} for c in analysis.conflicts]
    for found in answer.disagreements:
        first = checker.source(found.first.piece, found.first.quote)
        second = checker.source(found.second.piece, found.second.quote)
        if not first or not second:
            continue
        pair = {(s.doc, s.page, s.line) for s in (first, second)}
        labels = [shorten(found.first.statement, 300), shorten(found.second.statement, 300)]
        if (len(pair) == 2 and pair in pairs) or labels[0] == labels[1]:
            continue
        pairs.append(pair)
        review.conflicts.append(
            Conflict(
                key=f"ai:{len(review.conflicts) + 1}",
                topic=shorten(found.topic, 100),
                question=shorten(found.question, 300),
                important=True,
                subject="statement",
                options=[
                    ConflictOption(label=labels[0], quote=shorten(found.first.quote), source=first),
                    ConflictOption(label=labels[1], quote=shorten(found.second.quote), source=second),
                ],
                from_ai=True,
            )
        )

    review.gaps = [
        Gap(message=shorten(q.question, 300), advice=shorten(q.why_it_matters, 300), from_ai=True) for q in answer.questions[:8]
    ]
    review.discarded = checker.discarded


def picture_pages(documents: list[ParsedDocument]) -> list[int]:
    return [v.page for d in documents for v in d.visuals if v.image][:_MAX_PICTURES]


def _describe_diagrams(documents: list[ParsedDocument], images: Path, provider: AiProvider, review: AiReview) -> None:
    doc = next(d for d in documents if d.kind == DocKind.ARCHITECTURE)
    pages = picture_pages(documents)
    pictures = [Picture(f"Page {n}", images / f"page-{n}.png") for n in pages]
    instructions = (config.PROMPTS_DIR / "ai_diagrams.md").read_text(encoding="utf-8")
    answer = provider.ask(instructions, "Describe these pages.", DiagramAnswer, pictures)
    for item in answer.pages:
        if item.page in pages and item.description.strip():
            source = SourceRef(doc=doc.kind, filename=doc.filename, page=item.page)
            review.diagrams.append(Excerpt(text=shorten(item.description, 3000), source=source, from_ai=True))


def review_documents(
    documents: list[ParsedDocument],
    analysis: ProjectAnalysis,
    provider: AiProvider,
    images: Path | None = None,
) -> AiReview:
    """images is the folder with diagram pages, or None to leave pictures out."""
    pieces, text = number_pieces(documents)
    instructions = (config.PROMPTS_DIR / "ai_analysis.md").read_text(encoding="utf-8")
    review = AiReview(created=datetime.now(UTC), provider=provider.name, model=provider.model)
    _check(provider.ask(instructions, text, DocumentAnswer), pieces, analysis, review)
    if images is not None and picture_pages(documents):
        try:
            _describe_diagrams(documents, images, provider, review)
        except AiError as exc:  # the text result was paid for, so keep it
            review.notes.append(f"The diagrams could not be described. {exc}")
    if review.discarded:
        review.notes.append(
            f"{review.discarded} AI finding(s) were discarded because their quote was not in the document."
        )
    log.info("AI review: %s requirements added, %s items discarded", len(review.requirements), review.discarded)
    return review


def add_review(analysis: ProjectAnalysis, review: AiReview) -> ProjectAnalysis:
    result = analysis.model_copy(deep=True)
    extra = review.model_copy(deep=True)
    result.requirements += extra.requirements
    result.modules += extra.modules
    result.technologies = sorted(
        result.technologies + extra.technologies, key=lambda t: (t.category, t.name.lower())
    )
    result.tests += extra.tests
    result.conflicts += extra.conflicts
    result.gaps += extra.gaps
    for topic in result.topics:
        if topic.key == "architecture":
            topic.excerpts = extra.diagrams + topic.excerpts
    result.ai_model = f"{extra.model} ({extra.provider})"
    result.ai_notes = extra.notes
    return result
