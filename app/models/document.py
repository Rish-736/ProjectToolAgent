"""What a document looks like after it has been read, before any analysis."""

from enum import StrEnum

from pydantic import BaseModel, Field


class DocKind(StrEnum):
    ARCHITECTURE = "architecture"
    TESTING = "testing"
    CONTEXT = "context"

    @property
    def label(self) -> str:
        return {
            DocKind.ARCHITECTURE: "Architecture PDF",
            DocKind.TESTING: "Testing file",
            DocKind.CONTEXT: "Context file",
        }[self]


class BlockKind(StrEnum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    LIST_ITEM = "list_item"
    TABLE_ROW = "table_row"
    CODE = "code"


class SourceRef(BaseModel):
    """Points back to the exact place a piece of information came from."""

    doc: DocKind
    filename: str
    section: str = ""
    page: int | None = None
    line: int | None = None

    @property
    def where(self) -> str:
        if self.page is not None:
            return f"page {self.page}"
        if self.line is not None:
            return f"line {self.line}"
        return "location unknown"


class Block(BaseModel):
    kind: BlockKind
    text: str
    level: int = 0
    """Heading level. Zero for everything else."""
    cells: dict[str, str] = Field(default_factory=dict)
    """Column name to cell value. Only for table rows."""
    language: str = ""
    """Only for code blocks."""
    path: list[str] = Field(default_factory=list)
    """Headings above this block, outermost first."""
    page: int | None = None
    line: int | None = None

    @property
    def flat(self) -> str:
        return " ".join(self.text.split())


class VisualPage(BaseModel):
    """A page with a diagram or picture whose content was NOT interpreted."""

    page: int
    reason: str
    image: str | None = None
    """PNG file name inside the project's output folder."""


class ParsedDocument(BaseModel):
    kind: DocKind
    filename: str
    title: str = ""
    page_count: int | None = None
    blocks: list[Block] = Field(default_factory=list)
    visuals: list[VisualPage] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def ref(self, block: Block) -> SourceRef:
        path = block.path + ([block.flat] if block.kind == BlockKind.HEADING else [])
        return SourceRef(
            doc=self.kind,
            filename=self.filename,
            section=" > ".join(path),
            page=block.page,
            line=block.line,
        )
