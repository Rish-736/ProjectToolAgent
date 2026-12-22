"""The hard rule: without a real reason in the documents, a tool is rejected whatever its score."""

from app.discovery.needs import JS_SERVERS
from app.models.discovery import Candidate, Need
from app.models.project import ProjectAnalysis

# A web page cannot open a direct connection to these.
_SERVER_ONLY = {
    "Relational database", "Document or key-value database", "Cache", "Time-series database",
    "Vector database", "Search engine", "Messaging",
}


def rejection_reason(candidate: Candidate, needs: list[Need], analysis: ProjectAnalysis) -> str:
    """Empty when the candidate may be judged further."""
    traced = [n for n in needs if n.sources or n.requirement_ids or n.test_ids]
    if not traced:
        return "Nothing in your documents asks for it."
    technology = next((t for t in analysis.technologies if t.name == candidate.technology), None)
    if technology and technology.ruled_out:
        return f"You decided not to use {candidate.technology}."
    if all(n.aspect == "assistant" and n.only_proposed for n in traced):
        return f"{candidate.technology} is only an idea in your documents, so help for it would be too early."
    names = {t.name for t in analysis.technologies if not t.ruled_out}
    if (
        technology
        and technology.category in _SERVER_ONLY
        and "npm" in candidate.registry
        and all(n.aspect == "driver" for n in traced)
        and not names & JS_SERVERS
    ):
        return (
            f"The JavaScript part of your project appears to run in the browser, and a web page cannot connect to "
            f"{candidate.technology} directly."
        )
    return ""
