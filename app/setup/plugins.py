"""The short answer: which plugins to add to the coding assistant, and how to install each one."""

from pydantic import BaseModel

from app.models.project import ProjectAnalysis
from app.models.recommendation import Assistant, Evaluation, Recommendation, Verdict
from app.models.setup import Step, System
from app.setup.planner import plan_setup, selection_key


class PluginCard(BaseModel):
    item: Recommendation
    purpose: str
    steps: list[Step]
    now: bool
    """False when it only makes sense after a decision that is still open."""

    @property
    def needs_node(self) -> bool:
        connection = self.item.candidate.connection
        return bool(connection and connection.command and connection.command[0] == "npx")


def plugin_cards(analysis: ProjectAnalysis, evaluation: Evaluation, system: System) -> dict[Assistant, list[PluginCard]]:
    """For each assistant in use, the recommended plugins first and then those that depend on a decision."""
    shown = evaluation.pick(Verdict.ESSENTIAL, Verdict.RECOMMENDED, Verdict.OPTIONAL, assistant=True)
    nothing = {selection_key(r.candidate): False for r in evaluation.items if not r.planned}
    cards: dict[Assistant, list[PluginCard]] = {}
    for assistant in evaluation.assistants:
        key = "claude" if assistant == Assistant.CLAUDE else "codex"
        cards[assistant] = []
        for item in shown:
            if assistant not in item.assistants:
                continue
            # A plan with only this tool contains exactly the steps that belong to it.
            plan = plan_setup(analysis, evaluation, {**nothing, selection_key(item.candidate): True}, system)
            steps = next((s.steps for s in plan.sections if s.key == key), [])
            cards[assistant].append(PluginCard(item=item, purpose=item.needs[0].text, steps=steps, now=item.verdict != Verdict.OPTIONAL))
    return cards


def package_names(evaluation: Evaluation) -> list[str]:
    """Names of the packages that the project's own code still needs."""
    return [r.candidate.name for r in evaluation.pick(Verdict.ESSENTIAL, Verdict.RECOMMENDED, planned=False, assistant=False)]
