"""Runs every analysis step and puts the result together."""

import logging
from datetime import UTC, datetime

from app.analysis.architecture_analyzer import collect_topics, find_modules, find_project_name
from app.analysis.conflict_detector import find_conflicts
from app.analysis.requirement_extractor import extract_requirements
from app.analysis.technology_extractor import find_mentions, merge_mentions
from app.analysis.test_case_extractor import extract_tests
from app.analysis.text import by_kind, is_undecided, shorten
from app.models.document import BlockKind, DocKind, ParsedDocument
from app.models.project import (
    Certainty,
    DocumentSummary,
    Gap,
    Module,
    ProjectAnalysis,
    Requirement,
    Technology,
    TestCase,
    Topic,
)

log = logging.getLogger(__name__)


def _gaps(
    documents: list[ParsedDocument],
    topics: list[Topic],
    requirements: list[Requirement],
    modules: list[Module],
    technologies: list[Technology],
    tests: list[TestCase],
) -> list[Gap]:
    kinds = {d.kind for d in documents}
    gaps: list[Gap] = []

    def add(message: str, advice: str, critical: bool = False) -> None:
        gaps.append(Gap(message=message, advice=advice, critical=critical))

    if DocKind.ARCHITECTURE not in kinds:
        add("No architecture PDF was uploaded.", "Add it below. It normally describes most of the project.", True)
    if DocKind.TESTING not in kinds:
        add("No testing file was uploaded.", "Add it below so tests can be matched to requirements.", True)
    if kinds != {DocKind.TESTING}:
        if not requirements:
            add(
                "No requirements were found.",
                "Add a section called “Functional requirements” with one bullet for each thing the project must do.",
                True,
            )
        if not [t for t in technologies if not t.ruled_out]:
            add("No technologies were found.", "Add a “Technology stack” section that lists languages, frameworks and tools.", True)
        if not modules:
            add("No separate modules were found.", "Add a “Modules” section that names each part and says what it does.")
        filled = {t.key for t in topics if t.excerpts}
        for key, message, advice in [
            ("overview", "No section says what the project is.", "Add a short “Overview” section."),
            ("objectives", "No section describes the goals.", "Add an “Objectives” section."),
            ("architecture", "No section describes how the parts fit together.", "Add a “System architecture” section."),
            ("data_flow", "No section says how information moves between parts.", "Add a “Data flow” section if your project processes data."),
            ("constraints", "No limits are described, such as budget, time or platform.", "Add a “Constraints” section, or write that there are none."),
        ]:
            if key not in filled:
                add(message, advice)
    if DocKind.TESTING in kinds and not tests:
        add(
            "The testing file contains no tests that could be recognized.",
            "Give each test a heading like “TC-01: Login works”, or list them in a table with an ID and an expected result.",
            True,
        )
    unknown = sorted({i for t in tests for i in t.unknown_requirement_ids})
    if unknown and requirements:
        add(
            f"Tests refer to requirements that no document defines: {', '.join(unknown)}.",
            "Check for a typing mistake, or add the missing requirements.",
        )
    no_result = [t.id for t in tests if not t.expected and t.category not in ("acceptance", "edge case") and t.id_from_document]
    if no_result:
        add(
            f"These tests do not say what result to expect: {', '.join(no_result)}.",
            "Add an “Expected result” line to each. Without it, nobody can tell whether the test passed.",
        )
    for doc in documents:
        for block in doc.blocks:
            if block.kind not in (BlockKind.CODE, BlockKind.HEADING) and is_undecided(block.text):
                gaps.append(
                    Gap(
                        message=f"Still undecided: “{shorten(block.text, 200)}”",
                        advice="Decide this before you start building the part it affects.",
                        source=doc.ref(block),
                    )
                )
    return sorted(gaps, key=lambda g: not g.critical)


def analyze(documents: list[ParsedDocument], project_id: str) -> ProjectAnalysis:
    documents = by_kind(documents)
    requirements, requirement_versions = extract_requirements(documents)
    modules = find_modules(documents)
    mentions = find_mentions(documents)
    technologies = merge_mentions(mentions)
    tests, test_versions = extract_tests(documents, requirements, modules)
    topics = collect_topics(documents)
    name, name_certainty = find_project_name(documents)

    summaries = []
    for doc in documents:
        def count(items: list[Requirement] | list[Module] | list[Technology], kind: DocKind = doc.kind) -> int:
            return sum(any(s.doc == kind for s in item.sources) for item in items)

        summaries.append(
            DocumentSummary(
                kind=doc.kind,
                filename=doc.filename,
                title=doc.title,
                page_count=doc.page_count,
                requirements=count(requirements),
                modules=count(modules),
                technologies=count(technologies),
                tests=sum(t.source.doc == doc.kind for t in tests),
                warnings=doc.warnings,
                visuals=doc.visuals,
            )
        )
    log.info("Analyzed %s document(s): %s requirements, %s tests", len(documents), len(requirements), len(tests))
    return ProjectAnalysis(
        id=project_id,
        created=datetime.now(UTC),
        name=name,
        name_certainty=name_certainty,
        documents=summaries,
        topics=topics,
        requirements=[r for r in requirements if r.certainty != Certainty.UNKNOWN],
        modules=modules,
        technologies=[t for t in technologies if t.certainty != Certainty.UNKNOWN],
        tests=tests,
        conflicts=find_conflicts(mentions, requirement_versions, test_versions),
        gaps=_gaps(documents, topics, requirements, modules, technologies, tests),
    )
