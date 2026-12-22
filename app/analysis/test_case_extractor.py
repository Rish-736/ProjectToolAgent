"""Finds test cases. A description of a test is never treated as a test that ran."""

import re

from app.analysis.requirement_extractor import REQ_ID, id_key, normalize_id
from app.analysis.text import cell, section_matches, shorten, stable_id, words
from app.models.document import Block, BlockKind, DocKind, ParsedDocument
from app.models.project import Certainty, Module, Requirement, TestCase, TestNature, TestStatus

TEST_ID = re.compile(r"\b((?:TC|TEST|UT|IT|FT|PT|ST|AT|HT|MT|T|AC|EC|VT|E2E)[-_ ]?(?:[A-Z]{1,5}[-_])?\d{1,4}(?:\.\d{1,3})*)\b", re.I)
_LEADING_ID = re.compile(rf"^\W*(?:test(?: case)?\s+)?{TEST_ID.pattern}\W*[:.\-–—)\]|]*\s*(.*)$", re.I | re.S)
_TEST_HEADING = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+)?test(?: case)?\s*\d*\s*[:\-–—]\s*(.+)$", re.I)
_TEST_SECTION = re.compile(r"\btests?\b|\btesting\b|acceptance criteria|edge cases?|validation|verification|\bmanual (?:checks?|steps)|checklist", re.I)
# Outside the testing file, a list counts as tests only under a heading as specific as these.
_SPECIFIC_SECTION = re.compile(
    r"\b(?:unit|integration|functional|performance|security|acceptance|hardware|manual|end-to-end) (?:tests?|checks?)\b(?! requirement)|"
    r"acceptance criteria|edge cases?|test cases?",
    re.I,
)
_NOT_TESTS = re.compile(
    r"overview|introduction|objective|purpose|\bscope\b|environment|\btools?\b|strategy|setup|prerequisite|preparation|"
    r"schedule|coverage|exit criteria|entry criteria|reporting|test data",
    re.I,
)
_CATEGORIES = [
    (name, re.compile(pattern, re.I))
    for name, pattern in [
        ("unit", r"\bunit\b"),
        ("integration", r"\bintegration\b"),
        ("performance", r"\bperformance|\bload\b|\bstress\b|\bbenchmark"),
        ("security", r"\bsecurity|penetration"),
        ("hardware", r"\bhardware|\bbench\b|in[- ]the[- ]loop"),
        ("acceptance", r"\bacceptance"),
        ("edge case", r"\bedge\b|\bboundary"),
        ("manual", r"\bmanual"),
        ("end-to-end", r"end[- ]to[- ]end|\be2e\b"),
        ("functional", r"\bfunctional"),
        ("validation", r"\bvalidation"),
    ]
]
_FIELDS = re.compile(
    r"^\W*(expected(?: results?| outputs?| outcome| behaviou?r)?|steps?|procedure|test steps|input|command|run|"
    r"requirements?(?: ids?)?|related requirements?|covers|modules?|related module|type|category|status|current (?:implementation )?status|"
    r"description|precondition|automat(?:ed|able|ion))\W*?\s*[:|]\s*(.*)$",
    re.I | re.S,
)
_MANUAL = re.compile(r"\bmanual(?:ly)?\b|\bvisual(?:ly)? (?:inspect|check|confirm)|\bby (?:hand|eye)\b|\bobserve\b|\bhuman review", re.I)
_EXTERNAL = re.compile(
    r"\b(?:oscilloscope|multimeter|logic analy[sz]er|physical (?:device|board|sensor)|real (?:device|hardware|sensor|account)|"
    r"test bench|flight test|prototype board|requires? (?:\w+ ){0,3}(?:hardware|credentials|api key|account|license|subscription|device)|"
    r"sandbox account|third[- ]party (?:service|account)|on the (?:target )?(?:board|device))\b",
    re.I,
)
_NOT_AUTOMATED = re.compile(r"^\s*(?:no|not|cannot|manual)\b", re.I)
_CODE_TESTS = [
    (("python", "py"), re.compile(r"^\s*(?:async\s+)?def (test_\w+)", re.M)),
    (("javascript", "js", "typescript", "ts", "jsx", "tsx"), re.compile(r"^\s*(?:it|test)\(\s*[\"'`](.+?)[\"'`]", re.M)),
    (("java", "kotlin"), re.compile(r"@Test[\s\S]{0,80}?\b(?:void|fun)\s+(\w+)")),
    (("c", "cpp", "c++"), re.compile(r"\b(?:TEST|TEST_F)\(\s*(\w+\s*,\s*\w+)\s*\)")),
    (("go",), re.compile(r"^func (Test\w+)", re.M)),
    (("rust", "rs"), re.compile(r"#\[test\]\s*(?:async\s+)?fn (\w+)")),
]


def _category(block: Block, extra: str = "") -> str:
    for text in [extra, *reversed(block.path)]:
        for name, pattern in _CATEGORIES:
            if text and pattern.search(text):
                return name
    return "unspecified"


def classify(test: TestCase, evidence: str, automated: str = "") -> None:
    """The order matters: a hardware check done by hand is blocked by the hardware first."""
    if test.nature == TestNature.EXECUTABLE:
        test.status = TestStatus.NOT_RUN
    elif _EXTERNAL.search(evidence) or test.category == "hardware":
        test.nature, test.status = TestNature.EXTERNAL, TestStatus.BLOCKED
    elif _MANUAL.search(evidence) or test.category == "manual" or _NOT_AUTOMATED.match(automated):
        test.nature, test.status = TestNature.MANUAL, TestStatus.MANUAL
    else:
        test.nature, test.status = TestNature.SPECIFICATION, TestStatus.NOT_IMPLEMENTED


def _new(raw_id: str, title: str, block: Block, doc: ParsedDocument, extra: str = "") -> TestCase:
    return TestCase(
        id=normalize_id(raw_id) if raw_id else "",
        id_from_document=bool(raw_id),
        title=shorten(title, 240),
        category=_category(block, extra),
        nature=TestNature.SPECIFICATION,
        status=TestStatus.NOT_IMPLEMENTED,
        source=doc.ref(block),
    )


def _apply_field(test: TestCase, label: str, value: str) -> bool:
    label, value = label.lower(), value.strip()
    if label.startswith("expected"):
        test.expected = shorten(value, 500)
    elif label in ("steps", "step", "procedure", "test steps", "input", "precondition"):
        test.steps = shorten(f"{test.steps} {value}", 800)
    elif label in ("command", "run"):
        test.command = value
    elif "status" in label:
        test.claimed_status = shorten(value, 80)
    elif label in ("type", "category"):
        test.category = next((n for n, p in _CATEGORIES if p.search(value)), test.category)
    elif not label.startswith(("requirement", "related", "covers", "module", "automat", "description")):
        return False
    return True


def _from_code(block: Block, doc: ParsedDocument) -> list[TestCase]:
    tests = []
    for languages, pattern in _CODE_TESTS:
        if block.language and block.language not in languages:
            continue
        for match in pattern.finditer(block.text):
            test = _new("", match.group(1), block, doc)
            test.nature = TestNature.EXECUTABLE
            tests.append(test)
    return tests


def _from_document(doc: ParsedDocument) -> list[tuple[TestCase, str, str]]:
    """Return (test, all of its text, automation note) for each test."""
    found: list[tuple[TestCase, str, str]] = []
    current: TestCase | None = None  # a test that started at a heading and is still open
    current_path: list[str] = []
    evidence: list[str] = []
    automated = field = ""

    def close() -> None:
        nonlocal current, automated, field
        if current:
            found.append((current, "\n".join(evidence), automated))
        current, automated, field = None, "", ""

    for block in doc.blocks:
        in_section = section_matches(block, _TEST_SECTION)
        if doc.kind != DocKind.TESTING and not in_section:
            close()
            continue
        if current and block.path[: len(current_path)] != current_path:
            close()

        if block.kind == BlockKind.CODE and (code_tests := _from_code(block, doc)):
            found += [(t, block.text, "") for t in code_tests]
            continue

        if block.kind == BlockKind.HEADING:
            match = _LEADING_ID.match(block.flat)
            named = _TEST_HEADING.match(block.flat)
            if (match and match.group(2)) or named:
                close()
                current = _new(match.group(1) if match else "", match.group(2) if match else named.group(1), block, doc)
                current_path = [*block.path, block.text]
                evidence = [block.flat]
            continue

        if current:
            evidence.append(block.text)
            if block.kind == BlockKind.CODE:
                current.command = current.command or (block.text if "\n" not in block.text else "")
                continue
            if block.kind == BlockKind.TABLE_ROW:
                pairs = list(block.cells.values())
                lines = [f"{pairs[0]}: {pairs[1]}"] if len(pairs) == 2 else [block.text]
            else:
                lines = block.text.split("\n")
            for line in lines:
                if match := _FIELDS.match(line):
                    field = match.group(1).lower()
                    if field.startswith("automat"):
                        automated = match.group(2)
                    _apply_field(current, field, match.group(2))
                elif field.startswith("expected"):
                    current.expected = shorten(f"{current.expected} {line}", 500)
                else:
                    current.steps = shorten(f"{current.steps} {line}", 800)
            continue

        nearest = block.path[-1] if block.path else ""
        skip = bool(_NOT_TESTS.search(nearest)) or (
            doc.kind != DocKind.TESTING and not _SPECIFIC_SECTION.search(nearest)
        )
        if block.kind == BlockKind.TABLE_ROW:
            id_cell = next((v for v in block.cells.values() if TEST_ID.fullmatch(v.strip())), "")
            title = cell(block, "description", "test case", "test name", "scenario", "name", "title", "test", "case", "criterion", "criteria", "condition")
            if title == id_cell:
                title = max((v for v in block.cells.values() if v != id_cell), key=len, default="")
            has_expected = cell(block, "expected", "result", "pass criteria", "outcome")
            if not title or not (id_cell or (in_section and has_expected and not skip)):
                continue
            test = _new(id_cell, title, block, doc, cell(block, "type", "category", "level"))
            test.expected = shorten(has_expected, 500)
            test.steps = shorten(cell(block, "steps", "procedure", "input"), 800)
            test.command = cell(block, "command")
            test.claimed_status = shorten(cell(block, "status"), 80)
            found.append((test, block.text, cell(block, "automated", "automatable", "automation")))
        elif block.kind == BlockKind.LIST_ITEM:
            match = _LEADING_ID.match(block.flat)
            if match and match.group(2):
                found.append((_new(match.group(1), match.group(2), block, doc), block.text, ""))
            elif in_section and not skip and len(block.flat.split()) >= 3:
                found.append((_new("", block.flat, block, doc), block.text, ""))
    close()
    return found


def link(test: TestCase, evidence: str, requirements: list[Requirement], modules: list[Module]) -> None:
    known = {id_key(r.id): r.id for r in requirements}
    # A test ID such as "AT-1" can look like a requirement ID, so remove it first.
    text = evidence.replace(test.id, "") if test.id else evidence
    for match in REQ_ID.finditer(text):
        target = known.get(id_key(match.group(1)))
        if target and target not in test.requirement_ids:
            test.requirement_ids.append(target)
        elif not target and "-" in match.group(1):
            name = normalize_id(match.group(1))
            if name not in test.unknown_requirement_ids:
                test.unknown_requirement_ids.append(name)
    if test.requirement_ids:
        test.link_certainty = Certainty.DOCUMENTED
    elif not test.unknown_requirement_ids:
        test_words = words(f"{test.title} {test.expected}")
        best, best_score = None, 0.0
        for requirement in requirements:
            shared = test_words & words(requirement.text)
            score = len(shared) / (min(len(test_words), len(words(requirement.text))) or 1)
            if len(shared) >= 2 and score > best_score:
                best, best_score = requirement, score
        if best and best_score >= 0.5:
            test.requirement_ids = [best.id]
            test.link_certainty = Certainty.INFERRED
    where = f"{evidence}\n{test.source.section}"
    test.modules = [m.name for m in modules if re.search(rf"\b{re.escape(m.name)}\b", where, re.I)]


def extract_tests(
    documents: list[ParsedDocument], requirements: list[Requirement], modules: list[Module]
) -> tuple[list[TestCase], list[TestCase]]:
    """Return the merged list, and every version that was found before merging."""
    merged: list[TestCase] = []
    versions: list[TestCase] = []
    for doc in documents:
        if doc.kind == DocKind.ARCHITECTURE and any(d.kind == DocKind.TESTING for d in documents):
            continue  # the testing file is the authority when there is one
        for test, evidence, automated in _from_document(doc):
            classify(test, evidence, automated)
            link(test, evidence, requirements, modules)
            versions.append(test)
            same = next(
                (
                    m
                    for m in merged
                    if m.source.doc != test.source.doc
                    and ((m.id and id_key(m.id) == id_key(test.id)) or m.title.lower() == test.title.lower())
                ),
                None,
            )
            if same is None:
                merged.append(test.model_copy(deep=True))
    taken = {t.id for t in merged}
    for test in merged:
        if not test.id:
            test.id = stable_id("AUTO-T", test.title, taken)
    return merged, versions
