"""Collects the parts of the documents that describe the project: topics, modules and its name."""

import itertools
import re

from app.analysis.text import cell, is_undecided, shorten
from app.models.document import Block, BlockKind, DocKind, ParsedDocument, SourceRef
from app.models.project import Certainty, Excerpt, Module, Topic

# (key, title, headings that belong to it)
TOPICS: list[tuple[str, str, re.Pattern[str]]] = [
    (key, title, re.compile(pattern, re.I))
    for key, title, pattern in [
        ("tooling", "Help the developers need", r"\btooling\b|development tools?\b|tool requirements?"),
        ("overview", "What the project is", r"overview|\bvision\b|introduction|summary|abstract|background|problem (?:statement|being)|about\b"),
        ("objectives", "Goals", r"objective|\bgoals?\b|\baims?\b|\bpurpose|expected (?:final )?outcome|\bscope\b"),
        ("architecture", "How it is built", r"architect|system design|high[- ]level design|system components"),
        ("data_flow", "How information moves through it", r"data ?flow|work ?flow|process flow|pipeline|sequence"),
        ("interfaces", "Connections to other systems", r"interface|\bapis?\b|integration(?!.*test)|endpoint|protocol"),
        ("environment", "Hardware and software it needs", r"hardware|software requirement|environment|system requirement|bill of materials"),
        ("constraints", "Limits to respect", r"constraint|limitation|assumption|\bbudget"),
        ("plan", "Building plan and progress", r"implementation plan|roadmap|milestone|timeline|schedule|development plan|phases?\b|progress"),
        ("risks", "Known problems and risks", r"\brisks?\b|known (?:issue|problem|bug)|existing problems|challenges"),
    ]
]
_MAX_EXCERPTS = 12
_MODULE_SECTION = re.compile(r"\bmodules?\b|\bcomponents?\b|\bsubsystems?\b|\bservices\b", re.I)
_MODULE_HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:module|component|subsystem)\s*(?:\d+|[A-Z]\b)?\s*[:.\-–—]\s*(.+)$", re.I)
_NUMBERING = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+|M\d+\s*[-–—:.]+\s*)")
_NAMED_ITEM = re.compile(r"^([A-Z][\w /&+.-]{1,48}?)\s*(?::|\s[-–—])\s+(.{8,})$", re.S)
_NOT_A_MODULE = re.compile(
    r"overview|interaction|data ?flow|diagram|requirement|responsibilit|summary|introduction|^(?:note|example|figure|"
    r"table|input|output|purpose|description|status|priority|technology|dependencies|warning|important)s?$",
    re.I,
)
_SKIP_TITLE = re.compile(r"^(?:table of contents|contents|index|introduction|overview|executive summary|abstract|\d+(?:\.\d+)*\.?\s)", re.I)
_GENERIC_TITLE = re.compile(
    r"\s*[-–—:|]?\s*(?:project |system |software |technical )*(?:architecture|design|specification|testing|test plan|context|"
    r"requirements)(?: (?:document|specification|plan|overview|and design))*\s*$",
    re.I,
)


def topic_for(block: Block) -> str | None:
    """Use the closest heading that names a topic, so a specific section beats its parent."""
    for heading in reversed(block.path):
        for key, _, pattern in TOPICS:
            if pattern.search(heading):
                return key
    return None


def collect_topics(documents: list[ParsedDocument]) -> list[Topic]:
    topics = {key: Topic(key=key, title=title) for key, title, _ in TOPICS}
    for doc in documents:
        if doc.kind == DocKind.TESTING:
            continue
        for block in doc.blocks:
            if block.kind == BlockKind.HEADING:
                continue
            key = topic_for(block)
            if key and not (is_undecided(block.text) and len(block.flat.split()) < 6):
                text = block.text if block.kind == BlockKind.CODE else shorten(block.text, 500)
                topics[key].excerpts.append(Excerpt(text=text, source=doc.ref(block)))
    return list(topics.values())


def visible_excerpts(topic: Topic) -> list[Excerpt]:
    return topic.excerpts[:_MAX_EXCERPTS]


def find_modules(documents: list[ParsedDocument]) -> list[Module]:
    found: dict[str, Module] = {}

    def add(name: str, description: str, source: SourceRef) -> None:
        name = shorten(_NUMBERING.sub("", name).strip(" :.-–—*"), 60)
        if len(name) < 2 or _NOT_A_MODULE.search(name) or is_undecided(name):
            return
        key = re.sub(r"\b(?:the|module|component|subsystem|service)\b|\W", "", name.lower()) or name.lower()
        module = found.setdefault(key, Module(name=name, description="", sources=[]))
        module.description = module.description or shorten(description, 400)
        if source not in module.sources:
            module.sources.append(source)

    for doc in documents:
        if doc.kind == DocKind.TESTING:
            continue
        for i, block in enumerate(doc.blocks):
            source = doc.ref(block)
            parent = block.path[-1] if block.path else ""
            in_section = bool(_MODULE_SECTION.search(parent)) and not re.search(r"requirement|\btest", parent, re.I)
            if block.kind == BlockKind.HEADING:
                named = _MODULE_HEADING.match(block.flat)
                if named or in_section:
                    following = doc.blocks[i + 1] if i + 1 < len(doc.blocks) else None
                    body = following.text if following and following.kind in (BlockKind.PARAGRAPH, BlockKind.LIST_ITEM) else ""
                    if re.fullmatch(r"[\w ]{3,40}:", body.strip()):  # only a label, such as "Responsibilities:"
                        items = itertools.takewhile(lambda b: b.kind == BlockKind.LIST_ITEM, doc.blocks[i + 2 : i + 6])
                        body = " ".join(b.flat for b in items) or body
                    add(named.group(1) if named else block.flat, body, source)
            elif block.kind == BlockKind.TABLE_ROW:
                column = next(iter(block.cells), "")
                name = block.cells.get(column, "")
                if re.search(r"\bapis?\b|external|third[- ]party", parent, re.I):
                    continue  # services of other companies are not parts of this project
                if re.fullmatch(r"(?:\w+ )?(?:module|component|subsystem|service)s?(?: name)?", column, re.I) and name:
                    detail = cell(block, "description", "responsibility", "responsibilities", "purpose", "role", "function")
                    add(name, detail, source)
            elif block.kind == BlockKind.LIST_ITEM and in_section and (match := _NAMED_ITEM.match(block.text)):
                add(match.group(1), match.group(2), source)

    modules = list(found.values())
    for module in modules:
        module.mentions = [
            other.name
            for other in modules
            if other is not module and re.search(rf"\b{re.escape(other.name)}\b", module.description, re.I)
        ]
    return modules


def find_project_name(documents: list[ParsedDocument]) -> tuple[str, Certainty]:
    value = r"\W*[:|]\s*([^\n|]{2,80}?)\s*(?:\n|\||$)"
    label = re.compile(r"^\W*project (?:name|title)" + value, re.I)
    short = re.compile(r"^\W*project" + value, re.I)  # "Project: X" counts only at the very top
    places = [(label, b) for d in documents for b in d.blocks] + [(short, b) for d in documents for b in d.blocks[:4] if b.kind != BlockKind.HEADING]
    for pattern, block in places:
        if (match := pattern.match(block.text)) and not is_undecided(match.group(1)):
            return match.group(1).strip(" .*"), Certainty.DOCUMENTED
    for doc in documents:
        title = re.sub(r"^project\s*:\s*", "", doc.title.strip(), flags=re.I)
        if title and not _SKIP_TITLE.match(title) and len(title) <= 100:
            name = _GENERIC_TITLE.sub("", title).strip(" -–—:|")
            if name:
                return name, Certainty.INFERRED
    return "Untitled project", Certainty.UNKNOWN
