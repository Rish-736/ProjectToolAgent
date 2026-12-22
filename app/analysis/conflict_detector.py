"""Finds places where two documents disagree, and applies the user's answers.

Only clear disagreements are reported. The analyzer never picks a side by itself.
"""

import re
from difflib import SequenceMatcher
from itertools import combinations

from app.analysis.requirement_extractor import id_key, same_text
from app.analysis.technology_extractor import Mention
from app.models.document import DocKind
from app.models.project import (
    Certainty,
    Conflict,
    ConflictOption,
    ProjectAnalysis,
    Requirement,
    TestCase,
)

# A project normally has one of each. Two documents naming different ones is worth a question.
_ONE_OF_A_KIND = ("Relational database", "Backend framework", "Frontend framework", "Mobile framework", "Cloud platform", "Game engine")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _firm(mention: Mention) -> bool:
    return mention.certainty == Certainty.DOCUMENTED


def _compatible(a: str, b: str) -> bool:
    """3 and 3.11 agree, since one is only less exact. 3.10 and 3.11 do not."""
    first, second = a.split("."), b.split(".")
    size = min(len(first), len(second))
    return first[:size] == second[:size]


def _option(label: str, mention: Mention) -> ConflictOption:
    return ConflictOption(label=label, quote=mention.quote, source=mention.source)


def _versions(mentions: list[Mention]) -> list[Conflict]:
    conflicts = []
    names = dict.fromkeys(m.name for m in mentions)
    for name in names:
        firsts: dict[DocKind, Mention] = {}
        for m in mentions:
            if m.name == name and m.version and not m.ruled_out and _firm(m):
                firsts.setdefault(m.source.doc, m)
        chosen: list[Mention] = []
        for m in firsts.values():
            if not any(_compatible(m.version, other.version) for other in chosen):
                chosen.append(m)
        if len(chosen) > 1:
            conflicts.append(
                Conflict(
                    key=f"version:{name}".lower(),
                    topic=f"{name} version",
                    question=f"Your documents give different versions of {name}. Which one is right?",
                    important=True,
                    subject="version",
                    target=name,
                    options=[_option(f"{name} {m.version}", m) for m in chosen],
                )
            )
    return conflicts


def _choices(mentions: list[Mention]) -> list[Conflict]:
    conflicts = []
    for category in _ONE_OF_A_KIND:
        per_doc: dict[DocKind, dict[str, Mention]] = {}
        for m in mentions:
            if m.category == category and not m.ruled_out and _firm(m):
                per_doc.setdefault(m.source.doc, {}).setdefault(m.name, m)
        for (_, first), (_, second) in combinations(per_doc.items(), 2):
            if first.keys() & second.keys():
                continue
            options = {**first, **second}
            key = f"choice:{category}".lower()
            existing = next((c for c in conflicts if c.key == key), None)
            if existing:
                known = {o.label for o in existing.options}
                existing.options += [_option(n, m) for n, m in options.items() if n not in known]
                continue
            conflicts.append(
                Conflict(
                    key=key,
                    topic=category,
                    question=f"Your documents name a different {category.lower()}. Which one will the project use?",
                    important=True,
                    subject="technology",
                    options=[_option(n, m) for n, m in options.items()],
                )
            )
    return conflicts


def _use_or_not(mentions: list[Mention]) -> list[Conflict]:
    conflicts = []
    for name in dict.fromkeys(m.name for m in mentions):
        used = next((m for m in mentions if m.name == name and not m.ruled_out and _firm(m)), None)
        if not used:
            continue
        refused = next((m for m in mentions if m.name == name and m.ruled_out and m.source.doc != used.source.doc), None)
        if refused:
            conflicts.append(
                Conflict(
                    key=f"use:{name}".lower(),
                    topic=f"Using {name}",
                    question=f"One document uses {name} and another says not to. Will the project use it?",
                    important=True,
                    subject="use",
                    target=name,
                    options=[_option(f"Use {name}", used), _option(f"Do not use {name}", refused)],
                )
            )
    return conflicts


def _alike_except_numbers(a: str, b: str) -> bool:
    numbers_a, numbers_b = _NUMBER.findall(a), _NUMBER.findall(b)
    if not numbers_a or not numbers_b or numbers_a == numbers_b:
        return False
    return SequenceMatcher(None, _NUMBER.sub("#", a.lower()), _NUMBER.sub("#", b.lower())).ratio() >= 0.8


def _requirements(versions: list[Requirement]) -> list[Conflict]:
    conflicts: dict[str, Conflict] = {}
    for a, b in combinations(versions, 2):
        if a.sources[0].doc == b.sources[0].doc:
            continue
        shared_id = a.id and b.id and id_key(a.id) == id_key(b.id)
        if shared_id:
            differs = not same_text(a.text, b.text)
        else:
            differs = not (a.id and b.id) and _alike_except_numbers(a.text, b.text)
        if not differs:
            continue
        name = a.id or b.id
        numbers_differ = _NUMBER.findall(a.text) != _NUMBER.findall(b.text)
        key = f"requirement:{id_key(name) if name else ' '.join(_NUMBER.sub('#', a.text.lower()).split())}"
        conflicts.setdefault(
            key,
            Conflict(
                key=key,
                topic=f"Requirement {name}" if name else "A requirement with different numbers",
                question="Your documents describe this requirement differently. Which one is right?",
                important=numbers_differ,
                subject="requirement",
                target=name,
                options=[ConflictOption(label=v.text, quote=v.text, source=v.sources[0]) for v in (a, b)],
            ),
        )
    return list(conflicts.values())


def _tests(versions: list[TestCase]) -> list[Conflict]:
    conflicts = {}
    for a, b in combinations(versions, 2):
        if a.source.doc == b.source.doc or not (a.id and b.id) or id_key(a.id) != id_key(b.id):
            continue
        if a.expected and b.expected and not same_text(a.expected, b.expected):
            key = f"test:{id_key(a.id)}"
            conflicts[key] = Conflict(
                key=key,
                topic=f"Expected result of test {a.id}",
                question="Your documents expect different results from this test. Which one is right?",
                important=_NUMBER.findall(a.expected) != _NUMBER.findall(b.expected),
                subject="test",
                target=a.id,
                options=[ConflictOption(label=v.expected, quote=v.expected, source=v.source) for v in (a, b)],
            )
    return list(conflicts.values())


def find_conflicts(
    mentions: list[Mention], requirements: list[Requirement], tests: list[TestCase]
) -> list[Conflict]:
    found = [
        *_choices(mentions),
        *_use_or_not(mentions),
        *_versions(mentions),
        *_requirements(requirements),
        *_tests(tests),
    ]
    return sorted(found, key=lambda c: not c.important)


def apply_answers(analysis: ProjectAnalysis, answers: dict[str, str]) -> ProjectAnalysis:
    """Return a copy with the user's answers applied. The original stays unchanged."""
    result = analysis.model_copy(deep=True)
    technologies = {t.name: t for t in result.technologies}
    for conflict in result.conflicts:
        answer = answers.get(conflict.key)
        labels = [o.label for o in conflict.options]
        if answer is None or not (answer in labels or answer == KEEP_ALL):
            continue
        conflict.answer = answer
        if answer == KEEP_ALL:
            continue
        if conflict.subject == "technology":
            for label in labels:
                technologies[label].ruled_out = label != answer
        elif conflict.subject == "use":
            technologies[conflict.target].ruled_out = answer != labels[0]
        elif conflict.subject == "version":
            technologies[conflict.target].version = answer.removeprefix(conflict.target).strip()
        elif conflict.subject == "requirement":
            matches = [r for r in result.requirements if r.id == conflict.target or r.text in labels]
            for extra in matches[1:]:  # the losing wording, listed separately when it had no ID
                result.requirements.remove(extra)
                for test in result.tests:
                    test.requirement_ids = list(
                        dict.fromkeys(matches[0].id if i == extra.id else i for i in test.requirement_ids)
                    )
            if matches:
                matches[0].text = answer
        elif conflict.subject == "test":
            for test in result.tests:
                if test.id == conflict.target:
                    test.expected = answer
    return result


KEEP_ALL = "__keep_all__"
"""The user says both statements are true, for example two databases with different jobs."""
