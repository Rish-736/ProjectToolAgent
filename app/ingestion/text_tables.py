"""Finds tables that are drawn with spaces and dashes instead of | signs.

ChatGPT and Pandoc write them. Standard Markdown reads them as mixed-up text, and even takes the
closing line of dashes for the underline of a heading.
"""

import re
from dataclasses import dataclass

_COLUMNS = re.compile(r"^\s*-{3,}(?:\s+-{2,})+\s*$")
_RULE = re.compile(r"^\s*-{10,}\s*$")
_FENCE = re.compile(r"^\s*(?:```|~~~)")


@dataclass
class TextTable:
    line: int
    """The first line, counted from 1."""
    headers: list[str]
    rows: list[tuple[int, list[str]]]


def _cells(lines: list[str], starts: list[int]) -> list[str]:
    """Join the lines of one row, column by column."""
    ends = [*starts[1:], None]
    return [" ".join(" ".join(line[a:b] for line in lines).split()) for a, b in zip(starts, ends, strict=True)]


def _read(lines: list[str], at: int) -> tuple[int, int, TextTable] | None:
    """at is the line that marks the columns. Return the first line, the line after the end, and the table."""
    starts = [m.start() for m in re.finditer(r"-+", lines[at])]
    starts[0] = 0
    first = at
    while first and lines[first - 1].strip() and not _RULE.match(lines[first - 1]):
        first -= 1
    framed = first > 0 and bool(_RULE.match(lines[first - 1]))
    if not framed:
        first = at - 1  # the simple form has exactly one line of column titles
        if first < 0 or not lines[first].strip():
            return None
    headers = [h or f"Column {n}" for n, h in enumerate(_cells(lines[first:at], starts), 1)]

    rows: list[tuple[int, list[str]]] = []
    if framed:
        end = next((i for i in range(at + 1, len(lines)) if _RULE.match(lines[i]) or _COLUMNS.match(lines[i])), None)
        if end is None:
            return None
        group: list[int] = []
        for i in range(at + 1, end + 1):
            if i < end and lines[i].strip():
                group.append(i)
            elif group:
                rows.append((group[0] + 1, _cells([lines[n] for n in group], starts)))
                group = []
        first, end = first - 1, end + 1
    else:
        end = at + 1
        while end < len(lines) and lines[end].strip() and not _COLUMNS.match(lines[end]) and not _RULE.match(lines[end]):
            rows.append((end + 1, _cells([lines[end]], starts)))
            end += 1
        if end < len(lines) and lines[end].strip():
            end += 1  # an optional closing line of dashes
    return (first, end, TextTable(first + 1, headers, rows)) if rows else None


def take_tables(text: str) -> tuple[str, list[TextTable]]:
    """Return the text with these tables blanked out, so that all line numbers stay the same."""
    lines = text.split("\n")
    tables: list[TextTable] = []
    in_code = False
    i = 0
    while i < len(lines):
        if _FENCE.match(lines[i]):
            in_code = not in_code
        elif not in_code and _COLUMNS.match(lines[i]) and (found := _read(lines, i)):
            first, end, table = found
            lines[first:end] = [""] * (end - first)
            tables.append(table)
            i = end
            continue
        i += 1
    return "\n".join(lines), tables
