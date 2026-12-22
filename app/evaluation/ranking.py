"""Gives points to each candidate and turns them into a verdict.

Minimum Necessary Tooling: the best result is the shortest list that still does the job. Every rule
here can only make the list shorter or explain it. None can add a tool.
"""

from datetime import date, datetime

from app.evaluation.compatibility import Fit, check_runtime, runtime_notes
from app.evaluation.redundancy_checker import duplicates_in_plan, remove_duplicates
from app.evaluation.relevance_filter import rejection_reason
from app.models.discovery import Candidate, Check, Discovery, Kind, Need
from app.models.project import ProjectAnalysis
from app.models.recommendation import ASSISTANT_KINDS, Assistant, Evaluation, Points, Recommendation, Verdict

ELIGIBLE, REVIEW = 8, 6
_OLD_AFTER_DAYS = 730
# A program could also call these over the web by itself, so a package helps but is not required.
_REACHABLE_WITHOUT_PACKAGE = {"External service", "Data and AI", "Monitoring", "Cloud platform", "Interface or protocol"}
_BUILT_IN = {
    "pytest": "Python includes a simpler test tool called unittest. Use it if you want no extra package.",
    "Vitest": "Node.js includes a simple test tool (node --test). Use it if you want no extra package.",
    "Jest": "Node.js includes a simple test tool (node --test). Use it if you want no extra package.",
}


def _undecided(analysis: ProjectAnalysis) -> set[str]:
    """Technologies that an open disagreement could still remove. An open version is not a reason to wait."""
    found: set[str] = set()
    for conflict in analysis.open_conflicts:
        if conflict.subject == "technology":
            found |= {o.label for o in conflict.options}
        elif conflict.subject == "use":
            found.add(conflict.target)
    return found


def _unsure(candidate: Candidate, needs: list[Need], possible: list[Candidate]) -> str:
    """Why this candidate may not be needed at all. Empty when that is clear."""
    if all(n.unsure for n in needs):
        return needs[0].unsure
    ids = {n.id for n in needs if n.aspect == "driver"}
    if any(c is not candidate and c.registry != candidate.registry and ids & set(c.need_ids) for c in possible):
        return (
            f"Only the part that talks to {candidate.technology} needs it. Your project uses Python and JavaScript, "
            "and your documents do not say which of them that is."
        )
    return ""


def _points(
    candidate: Candidate, needs: list[Need], analysis: ProjectAnalysis, now: datetime, unsure: str
) -> tuple[list[Points], list[str]]:
    attention: list[str] = list(candidate.warnings)
    helper = candidate.kind in ASSISTANT_KINDS
    requested = any(n.requested for n in needs)
    ideas_only = all(n.only_proposed for n in needs)

    if ideas_only:
        need = Points(criterion="Your documents need it", points=1, maximum=3, reason="Your documents mention it only as an idea.")
        benefit = Points(criterion="It helps building or testing", points=1, maximum=2, reason="Only if you decide to use the idea.")
    elif helper and not requested:
        need = Points(criterion="Your documents need it", points=1, maximum=3, reason=f"Your documents name {candidate.technology}, but do not ask for this help.")
        benefit = Points(criterion="It helps building or testing", points=1, maximum=2, reason="It can save time, but the documents do not show how much.")
    elif unsure:
        need = Points(criterion="Your documents need it", points=1, maximum=3, reason=unsure)
        benefit = Points(criterion="It helps building or testing", points=1, maximum=2, reason="Only in that part.")
    else:
        from_ai = all(n.from_ai for n in needs)
        need = Points(
            criterion="Your documents need it", points=2 if from_ai else 3, maximum=3,
            reason="An AI model found this in your documents. Check it." if from_ai else needs[0].reason,
        )
        what = "Your tests cannot run without a tool like this." if any(n.test_ids and not n.planned for n in needs) else "The work depends on it."
        benefit = Points(criterion="It helps building or testing", points=2, maximum=2, reason="Your documents ask for this help." if helper else what)

    built_in = _BUILT_IN.get(candidate.technology) if not any(n.planned for n in needs) else None
    alternative = Points(
        criterion="Nothing you have already does this", points=1 if built_in else 2, maximum=2,
        reason=built_in or "No tool in your documents does the same job.",
    )

    problems = [f"Not confirmed: {e.claim}. {e.detail}." for e in candidate.evidence if e.result != Check.CONFIRMED]
    fit, message = check_runtime(candidate, analysis)
    if message and fit != Fit.UNKNOWN:  # an unknown version is mentioned once for the whole plan
        attention.append(message)
    old = _days_old(candidate.updated, now)
    if old is not None and old > _OLD_AFTER_DAYS:
        problems.append(f"Its last update was on {candidate.updated}.")
    attention += problems
    if fit == Fit.NO or candidate.warnings:
        health = Points(criterion="It fits and is maintained", points=0, maximum=2, reason=(candidate.warnings or [message])[0])
    elif problems or fit in (Fit.UNKNOWN, Fit.OLDER):
        health = Points(criterion="It fits and is maintained", points=1, maximum=2, reason=(problems or [message])[0])
    else:
        health = Points(criterion="It fits and is maintained", points=2, maximum=2, reason="All checks were confirmed.")

    # An account or a private key is lasting work. For help that nobody asked for, it is too much.
    heavy = helper and ("private value" in candidate.sign_in or "ask you to sign in" in candidate.sign_in)
    effort = Points(
        criterion="The effort is worth it", points=0 if heavy and not requested else 1, maximum=1,
        reason="It needs an account or a private key." if heavy else "Little setup compared with its use.",
    )
    return [need, benefit, alternative, health, effort], attention


def _days_old(updated: str, now: datetime) -> int | None:
    try:
        return (now.date() - date.fromisoformat(updated)).days
    except ValueError:
        return None


def _verdict(
    score: int, candidate: Candidate, needs: list[Need], analysis: ProjectAnalysis, unsure: str
) -> tuple[Verdict, str]:
    name = candidate.technology
    planned = any(n.planned for n in needs)
    if score < REVIEW:
        return Verdict.REJECTED, unsure or "Its benefit for this project is too small for the work it brings."
    if score < ELIGIBLE:
        if all(n.only_proposed for n in needs):
            return Verdict.OPTIONAL, f"Only if you decide to use {name}."
        if candidate.kind in ASSISTANT_KINDS:
            return Verdict.OPTIONAL, f"The project runs without it. Consider it if you often ask your assistant to work with {name}."
        return Verdict.OPTIONAL, unsure or "It could help, but the documents do not show a clear need."
    if planned:
        return Verdict.ESSENTIAL, "Your documents chose it."
    if any(n.aspect == "driver" for n in needs):
        category = next((t.category for t in analysis.technologies if t.name == name), "")
        if category in _REACHABLE_WITHOUT_PACKAGE:
            return Verdict.RECOMMENDED, f"It is the usual way for code to use {name}. Without it you would write that code yourself."
        return Verdict.ESSENTIAL, f"Your code needs it to talk to {name}."
    if candidate.kind in ASSISTANT_KINDS:
        return Verdict.RECOMMENDED, "Your documents ask for this help."
    tests = [i for n in needs for i in n.test_ids]
    count = "1 test that needs" if len(tests) == 1 else f"{len(tests)} tests that need"
    return Verdict.RECOMMENDED, f"Your documents describe {count} a tool like this, and name none."


def evaluate(analysis: ProjectAnalysis, discovery: Discovery, assistants: list[Assistant]) -> Evaluation:
    by_id = {n.id: n for n in discovery.needs}
    undecided = _undecided(analysis)
    results: dict[int, Recommendation] = {}
    open_items: list[int] = []

    reasons = [
        rejection_reason(c, [by_id[k] for k in c.need_ids if k in by_id], analysis) for c in discovery.candidates
    ]
    possible = [c for c, reason in zip(discovery.candidates, reasons, strict=True) if not reason and c.kind == Kind.PACKAGE]
    unsure: dict[int, str] = {}

    for i, candidate in enumerate(discovery.candidates):
        needs = [by_id[k] for k in candidate.need_ids if k in by_id]
        planned = any(n.planned for n in needs)
        reason = reasons[i]
        unsure[i] = _unsure(candidate, needs, possible) if needs else ""
        points, attention = _points(candidate, needs, analysis, discovery.created, unsure[i]) if needs else ([], [])
        item = Recommendation(
            candidate=candidate, needs=needs, verdict=Verdict.REJECTED, planned=planned,
            installed=any(n.installed for n in needs), why=reason, points=points, attention=attention,
        )
        results[i] = item
        if reason:
            continue
        if candidate.technology in undecided:
            item.verdict, item.why = Verdict.WAITING, f"Your documents disagree about {candidate.technology}. Settle that first."
            continue
        open_items.append(i)

    scores = {id(results[i].candidate): results[i].score for i in open_items}
    dropped, serves = remove_duplicates(
        [(results[i].candidate, results[i].needs) for i in open_items], analysis, set(assistants), lambda c: scores[id(c)]
    )
    for position, i in enumerate(open_items):
        item = results[i]
        if position in dropped:
            item.why = dropped[position]
            item.points[2] = Points(criterion=item.points[2].criterion, points=0, maximum=2, reason=dropped[position])
            continue
        item.verdict, item.why = _verdict(item.score, item.candidate, item.needs, analysis, unsure[i])
        item.assistants = sorted(serves.get(position, set()))
    for position in dropped:  # do not say "another tool does this" when that one was rejected as well
        item, i = results[open_items[position]], open_items[position]
        ids = {n.id for n in item.needs}
        rivals = [results[k] for p, k in enumerate(open_items) if p not in dropped and ids & {n.id for n in results[k].needs}]
        if unsure[i] and rivals and all(r.verdict == Verdict.REJECTED for r in rivals):
            item.why = unsure[i]
    order = list(Verdict)
    items = sorted(results.values(), key=lambda r: (order.index(r.verdict), -r.score))
    kept = [r.candidate for r in items if r.verdict in (Verdict.ESSENTIAL, Verdict.RECOMMENDED)]
    notes = [*duplicates_in_plan(analysis), *runtime_notes(kept, analysis)]
    return Evaluation(assistants=assistants, items=items, notes=notes)
