"""Reads a PDF into blocks, keeping page numbers.

A PDF stores positioned text, not headings and lists, so structure is worked out from font
size, boldness, numbering and bullet symbols. Pages with diagrams are reported and rendered as
pictures. Their content is never guessed.
"""

import logging
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from app import config
from app.ingestion.errors import DocumentError
from app.models.document import Block, BlockKind, DocKind, ParsedDocument, VisualPage

log = logging.getLogger(__name__)
pymupdf.no_recommend_layout()  # stops an advertisement for another package from being printed

_BULLET = re.compile(r"^\s*(?:[•●○◦▪■□‣⁃·\uf0b7\uf0a7]|[-–*o](?=\s)|\(?\d{1,2}[.)](?=\s)|[a-z]\)(?=\s))\s*")
_BULLET_ONLY = re.compile(r"^\s*(?:[•●○◦▪■□‣⁃·\uf0b7\uf0a7–*o-]|\(?\d{1,2}[.)])\s*$")
_NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,4})\.?\s+(?=[A-Z])")
_MONO = re.compile(r"mono|courier|consol|menlo|code", re.I)
# Without this, "fixed" can come out with the single character "\ufb01" and no longer match searches.
_TEXT_FLAGS = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES
_VISUAL_SHARE = 0.03  # a picture smaller than 3% of the page is treated as decoration


@dataclass
class _Line:
    text: str
    size: float
    bold: bool
    mono: bool
    page: int
    bbox: pymupdf.Rect
    page_height: float


def _open(data: bytes) -> pymupdf.Document:
    if b"%PDF-" not in data[:1024]:
        raise DocumentError(
            "This is not a PDF file, even if its name ends in .pdf. If it is a Word document, "
            "open it and choose Save As > PDF."
        )
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        log.warning("PDF could not be opened: %s", exc)
        raise DocumentError(
            "This PDF is damaged and cannot be opened. Try exporting or downloading it again."
        ) from exc
    if doc.needs_pass:
        raise DocumentError(
            "This PDF is protected by a password. Save a copy without a password and upload that."
        )
    if doc.page_count == 0:
        raise DocumentError("This PDF has no pages.")
    if doc.page_count > config.MAX_PDF_PAGES:
        raise DocumentError(
            f"This PDF has {doc.page_count} pages. The limit is {config.MAX_PDF_PAGES}. "
            "Upload only the part that describes your project."
        )
    return doc


def _lines(page: pymupdf.Page, skip: list[pymupdf.Rect]) -> Iterable[_Line]:
    for block in page.get_text("dict", flags=_TEXT_FLAGS, sort=True)["blocks"]:
        for raw in block.get("lines", []):
            spans = [s for s in raw["spans"] if s["text"].strip()]
            text = "".join(s["text"] for s in raw["spans"]).rstrip()
            if not spans:
                continue
            box = pymupdf.Rect(raw["bbox"])
            centre = (box.tl + box.br) / 2
            if any(centre in area for area in skip):
                continue
            main = max(spans, key=lambda s: len(s["text"]))
            yield _Line(
                text=text,
                size=round(main["size"], 1),
                bold=all(s["flags"] & pymupdf.TEXT_FONT_BOLD or "bold" in s["font"].lower() for s in spans),
                mono=all(s["flags"] & pymupdf.TEXT_FONT_MONOSPACED or _MONO.search(s["font"]) for s in spans),
                page=page.number + 1,
                bbox=box,
                page_height=page.rect.height,
            )


def _join_same_row(lines: list[_Line]) -> list[_Line]:
    """Attach a bullet symbol to the text beside it when the PDF stores them separately."""
    out: list[_Line] = []
    for line in lines:
        prev = out[-1] if out else None
        same_row = prev and prev.page == line.page and abs(prev.bbox.y1 - line.bbox.y1) < line.size * 0.5
        if prev and same_row and _BULLET_ONLY.match(prev.text) and line.bbox.x0 >= prev.bbox.x0:
            prev.text = f"{prev.text.strip()} {line.text.strip()}"
            prev.size, prev.bold, prev.mono = line.size, line.bold, line.mono
            prev.bbox = prev.bbox | line.bbox
        else:
            out.append(line)
    return out


def _drop_running_headers(lines: list[_Line], pages: int) -> tuple[list[_Line], int]:
    """Remove page headers, footers and page numbers that repeat in the page margins."""
    if pages < 3:
        return lines, 0

    def key(line: _Line) -> str | None:
        in_margin = line.bbox.y1 < line.page_height * 0.09 or line.bbox.y0 > line.page_height * 0.91
        return re.sub(r"\d+", "#", line.text.strip()) if in_margin else None

    seen = Counter(k for k, _ in {(key(line), line.page) for line in lines} if k)
    repeated = {k for k, count in seen.items() if count >= max(3, pages * 0.5)}
    kept = [line for line in lines if key(line) not in repeated]
    return kept, len(repeated)


def _heading_level(line: _Line, body: float, sizes: list[float]) -> int:
    text = line.text.strip()
    if len(text) > 120 or line.mono or not re.search(r"[A-Za-z]", text):
        return 0
    number = _NUMBERED.match(text)
    bigger = line.size > body * 1.08
    ends_like_prose = text.endswith((".", ",", ";", ":"))
    if not bigger and not (line.bold and not ends_like_prose and len(text) <= 90):
        return 0
    if _BULLET.match(text) and not bigger and not number:
        return 0
    if number:
        return number.group(1).count(".") + 2  # level 1 is kept for the document title
    if bigger:
        return min(sizes.index(line.size) + 1, 5)
    return 6


def _blocks(lines: list[_Line], tables: dict[int, list[tuple[float, list[Block]]]]) -> list[Block]:
    weight: Counter[float] = Counter()
    for line in lines:
        weight[line.size] += len(line.text)
    body = weight.most_common(1)[0][0] if weight else 10.0
    sizes = sorted((s for s in weight if s > body * 1.08), reverse=True)

    blocks: list[Block] = []
    path: list[tuple[int, str]] = []
    pending = {page: list(items) for page, items in tables.items()}
    prev: _Line | None = None
    item_left = 0.0  # left edge of the current list item

    def flush_tables(page: int, y: float) -> bool:
        flushed = False
        for number in sorted(p for p in pending if p <= page):
            while pending[number] and (number < page or pending[number][0][0] <= y):
                for table_row in pending[number].pop(0)[1]:
                    table_row.path = [h for _, h in path]
                    blocks.append(table_row)
                    flushed = True
        return flushed

    for line in lines:
        if flush_tables(line.page, line.bbox.y0):
            prev = None
        text = line.text.strip()
        level = _heading_level(line, body, sizes)
        last = blocks[-1] if blocks else None
        gap = line.bbox.y0 - prev.bbox.y1 if prev and prev.page == line.page else None
        close = gap is not None and gap < line.size * 0.75
        same_style = prev is not None and prev.size == line.size and prev.bold == line.bold

        if level:
            if last and last.kind == BlockKind.HEADING and close and same_style and not _NUMBERED.match(text):
                last.text = f"{last.text} {text}"  # a long heading that wrapped onto a second line
                path[-1] = (path[-1][0], last.text)
            else:
                while path and path[-1][0] >= level:
                    path.pop()
                blocks.append(
                    Block(kind=BlockKind.HEADING, text=text, level=level, page=line.page, path=[h for _, h in path])
                )
                path.append((level, text))
        elif line.mono:
            if last and last.kind == BlockKind.CODE and prev is not None and prev.mono:
                last.text += "\n" + line.text
            else:
                blocks.append(Block(kind=BlockKind.CODE, text=line.text, page=line.page, path=[h for _, h in path]))
        elif bullet := _BULLET.match(line.text):
            content = line.text[bullet.end():].strip()
            item_left = line.bbox.x0
            if content:
                blocks.append(
                    Block(kind=BlockKind.LIST_ITEM, text=content, page=line.page, path=[h for _, h in path])
                )
        elif (
            last
            and last.kind in (BlockKind.PARAGRAPH, BlockKind.LIST_ITEM)
            and prev is not None
            # Text further left than the bullet is a new paragraph, not more of the list item.
            and not (last.kind == BlockKind.LIST_ITEM and line.bbox.x0 < item_left - 2)
            and (close or (gap is None and prev.page == line.page - 1 and not last.text.endswith((".", ":"))))
        ):
            if re.search(r"[a-z]-$", last.text) and text[:1].islower():
                last.text = last.text[:-1] + text
            else:
                last.text += "\n" + text
        else:
            blocks.append(Block(kind=BlockKind.PARAGRAPH, text=text, page=line.page, path=[h for _, h in path]))
        prev = line
    flush_tables(10**9, 0)
    return blocks


def _tables(page: pymupdf.Page) -> tuple[list[tuple[float, list[Block]]], list[pymupdf.Rect]]:
    found, areas = [], []
    for table in page.find_tables().tables:
        rows = [[" ".join((c or "").split()) for c in r] for r in table.extract()]
        if len(rows) < 2 or len(rows[0]) < 2:
            continue
        filled = sum(bool(c) for r in rows for c in r) / sum(len(r) for r in rows)
        if filled < 0.5:  # boxes in a diagram can look like a mostly empty table
            continue
        headers = [h or f"Column {n}" for n, h in enumerate(rows[0], 1)]
        blocks = [
            Block(
                kind=BlockKind.TABLE_ROW,
                text=" | ".join(c for c in row if c),
                cells=dict(zip(headers, row, strict=False)),
                page=page.number + 1,
            )
            for row in rows[1:]
            if any(row)
        ]
        area = pymupdf.Rect(table.bbox)
        found.append((area.y0, blocks))
        areas.append(area)
    return sorted(found, key=lambda item: item[0]), areas


def _visual_reason(page: pymupdf.Page, tables: list[pymupdf.Rect]) -> str | None:
    total = abs(page.rect.get_area()) or 1
    pictures = [pymupdf.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
    if any(abs(r.get_area()) / total > _VISUAL_SHARE for r in pictures if not r.is_empty):
        return "picture"
    drawings = [
        d for d in page.get_drawings() if not any(d["rect"].intersects(area + (-3, -3, 3, 3)) for area in tables)
    ]
    # One or two shapes are usually a line or a shaded box. A diagram has several.
    if len(drawings) >= 4:
        for area in page.cluster_drawings(drawings=drawings):
            if abs((area & page.rect).get_area()) / total > _VISUAL_SHARE:
                return "diagram"
    return None


def read_pdf(data: bytes, filename: str, kind: DocKind, image_dir: Path) -> ParsedDocument:
    """image_dir receives one PNG for each page with a diagram or picture."""
    warnings: list[str] = []
    lines: list[_Line] = []
    tables: dict[int, list[tuple[float, list[Block]]]] = {}
    visuals: list[VisualPage] = []
    textless: list[int] = []
    unreadable: list[int] = []

    with _open(data) as doc:
        for index in range(doc.page_count):
            number = index + 1
            try:
                page = doc[index]
                tables[number], areas = _tables(page)
                page_lines = list(_lines(page, areas))
                reason = _visual_reason(page, areas)
            except Exception:
                log.exception("Page %s of the PDF could not be read", number)
                unreadable.append(number)
                continue
            lines += page_lines
            if not page_lines and not tables[number]:
                textless.append(number)
            if reason:
                visual = VisualPage(page=number, reason=reason)
                if len(visuals) < config.MAX_RENDERED_PAGES:
                    image_dir.mkdir(parents=True, exist_ok=True)
                    visual.image = f"page-{number}.png"
                    page.get_pixmap(dpi=110).save(image_dir / visual.image)
                visuals.append(visual)
        pages = doc.page_count
        meta_title = ((doc.metadata or {}).get("title") or "").strip()

    if len(textless) + len(unreadable) == pages:
        raise DocumentError(
            "No text could be found in this PDF. It is probably a scan, which is a photo of each "
            "page. Export the PDF from the program it was written in, or run it through a text "
            "recognition (OCR) tool first."
        )
    if unreadable:
        warnings.append(f"These pages could not be read and are missing from the analysis: {_join(unreadable)}.")
    if textless:
        warnings.append(
            f"These pages have no readable text (blank or scanned): {_join(textless)}. "
            "Anything written on them is missing from the analysis."
        )
    if visuals:
        warnings.append(
            f"Pages with diagrams or pictures: {_join(v.page for v in visuals)}. Labels stored as text "
            "were read, but arrows, shapes and pictures were not interpreted. Please check these pages yourself."
        )
    if len(visuals) > config.MAX_RENDERED_PAGES:
        warnings.append(f"Only the first {config.MAX_RENDERED_PAGES} of those pages are shown as pictures.")

    lines, dropped = _drop_running_headers(_join_same_row(lines), pages)
    if dropped:
        log.info("Ignored %s repeating page header or footer lines", dropped)
    blocks = _blocks(lines, tables)
    if not any(b.kind == BlockKind.HEADING for b in blocks):
        warnings.append(
            "No headings were recognized in this PDF, so the analyzer cannot tell which part is "
            "about what. Results may be less complete."
        )
    first_heading = next((b.text for b in blocks if b.kind == BlockKind.HEADING), "")
    return ParsedDocument(
        kind=kind,
        filename=filename,
        title=first_heading or meta_title,
        page_count=pages,
        blocks=blocks,
        visuals=visuals,
        warnings=warnings,
    )


def _join(numbers: Iterable[int]) -> str:
    return ", ".join(str(n) for n in numbers)
