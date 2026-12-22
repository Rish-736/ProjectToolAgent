"""Reads Markdown into blocks, keeping line numbers."""

from markdown_it import MarkdownIt
from markdown_it.token import Token

from app.ingestion.errors import DocumentError
from app.ingestion.text_tables import take_tables
from app.models.document import Block, BlockKind, DocKind, ParsedDocument

_parser = MarkdownIt("commonmark").enable(["table", "strikethrough"])


def decode_text(data: bytes) -> tuple[str, list[str]]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16"), []
        except UnicodeDecodeError as exc:
            raise DocumentError(
                "This file's text could not be read. Open it in a text editor, "
                "choose Save As, pick the UTF-8 encoding, and upload it again."
            ) from exc
    if b"\x00" in data:
        raise DocumentError(
            "This does not look like a text file. Upload a Markdown file: plain text "
            "that usually ends in .md."
        )
    try:
        return data.decode("utf-8-sig"), []
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), [
            "The file is not saved as UTF-8, so some special characters may look wrong. "
            "The rest was read normally."
        ]


def _plain(inline: Token) -> str:
    """Text without Markdown symbols. Line breaks stay, since 'Expected: x' lines rely on them."""
    parts: list[str] = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append("\n")
        elif child.type == "image":
            parts.append(f"[image: {child.content or child.attrs.get('src', '')}]")
    return "".join(parts).strip()


def read_markdown(data: bytes, filename: str, kind: DocKind) -> ParsedDocument:
    text, warnings = decode_text(data)
    if not text.strip():
        raise DocumentError("This file is empty. Check that you picked the right file.")

    blocks: list[Block] = []
    path: list[tuple[int, str]] = []
    list_depth = 0
    item_open = False  # True until the first text of the current list item is stored
    headers: list[str] = []
    row: list[str] | None = None
    row_line = 0
    in_head = False
    images = 0

    def add(block_kind: BlockKind, content: str, line: int, **extra: object) -> None:
        if content.strip():
            blocks.append(
                Block(kind=block_kind, text=content, line=line, path=[h for _, h in path], **extra)
            )

    text, tables = take_tables(text.replace("\r\n", "\n"))

    def add_tables(before: float) -> None:
        while tables and tables[0].line < before:
            table = tables.pop(0)
            titles = [_plain(_parser.parseInline(h)[0]) for h in table.headers]
            for number, values in table.rows:
                row_cells = [_plain(_parser.parseInline(v)[0]) for v in values]
                add(BlockKind.TABLE_ROW, " | ".join(c for c in row_cells if c), number, cells=dict(zip(titles, row_cells, strict=False)))

    tokens = _parser.parse(text)
    for i, tok in enumerate(tokens):
        line = tok.map[0] + 1 if tok.map else row_line
        if tok.map:
            add_tables(line)
        if tok.type == "heading_open":
            level, title = int(tok.tag[1]), " ".join(_plain(tokens[i + 1]).split())
            while path and path[-1][0] >= level:
                path.pop()
            add(BlockKind.HEADING, title, line, level=level)
            path.append((level, title))
        elif tok.type in ("bullet_list_open", "ordered_list_open"):
            list_depth += 1
        elif tok.type in ("bullet_list_close", "ordered_list_close"):
            list_depth -= 1
        elif tok.type == "list_item_open":
            item_open = True
        elif tok.type == "thead_open":
            in_head, headers = True, []
        elif tok.type == "thead_close":
            in_head = False
        elif tok.type == "tr_open":
            row, row_line = [], line
        elif tok.type == "tr_close" and row is not None:
            if in_head:
                headers = [h or f"Column {n}" for n, h in enumerate(row, 1)]
            else:
                cells = dict(zip(headers, row, strict=False))
                add(BlockKind.TABLE_ROW, " | ".join(c for c in row if c), row_line, cells=cells)
            row = None
        elif tok.type in ("fence", "code_block"):
            language = (tok.info.split() or [""])[0].lower()
            add(BlockKind.CODE, tok.content.rstrip(), line, language=language)
        elif tok.type == "inline":
            images += sum(child.type == "image" for child in tok.children or [])
            content = _plain(tok)
            if row is not None:
                row.append(" ".join(content.split()))
            elif i and tokens[i - 1].type == "heading_open":
                continue
            elif list_depth and item_open:
                item_open = False
                for box in ("[ ]", "[x]", "[X]"):
                    content = content.removeprefix(box)
                add(BlockKind.LIST_ITEM, content.strip(), line)
            else:
                add(BlockKind.PARAGRAPH, content, line)

    add_tables(float("inf"))

    if images:
        warnings.append(
            f"This file links to {images} picture(s). Pictures inside Markdown files are not "
            "uploaded with the file, so anything shown only in them is missing here."
        )
    if not any(b.kind == BlockKind.HEADING for b in blocks):
        warnings.append(
            "This file has no headings (lines that start with #). Headings help the analyzer "
            "see which part is about what, so results may be less complete."
        )
    title = next((b.text for b in blocks if b.kind == BlockKind.HEADING), "")
    return ParsedDocument(
        kind=kind, filename=filename, title=title, blocks=blocks, warnings=warnings
    )
