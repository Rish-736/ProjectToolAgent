import pytest

from app.analysis.conflict_detector import KEEP_ALL, apply_answers
from app.models.project import Certainty, TestNature, TestStatus
from tests.conftest import run


def tech(analysis):
    return {t.name: t for t in analysis.technologies}


# Requirements


def test_document_ids_are_kept_and_missing_ids_are_marked():
    a = run(architecture="# X\n## Functional requirements\n- FR-7: The app shall log in users.\n- Export data as CSV files\n")
    assert [(r.id, r.id_from_document) for r in a.requirements] == [("FR-7", True), ("AUTO-001", False)]
    assert a.requirements[0].sources[0].line == 3


def test_requirement_in_prose_is_inferred_only_when_wording_is_weak():
    a = run(architecture="# X\n## Design\nThe server must keep logs for a year. The page should load icons lazily. Birds fly.\n")
    assert [r.certainty for r in a.requirements] == [Certainty.DOCUMENTED, Certainty.INFERRED]


def test_requirement_heading_uses_its_body_as_detail_only():
    a = run(architecture="# X\n## Requirements\n### FR-1: User login\nThe user must enter an email.\n### FR-2: Logout works\n")
    assert [r.id for r in a.requirements] == ["FR-1", "FR-2"]


def test_requirement_kinds():
    a = run(
        architecture="# X\n## Requirements\n- NFR-1: The page must load quickly.\n- Reply within 200 ms to every call\n"
        "## Constraints\n- The budget is 100 dollars.\n"
    )
    assert [r.kind for r in a.requirements] == ["non-functional", "non-functional", "constraint"]


def test_same_requirement_in_two_documents_is_merged():
    a = run(
        architecture="# X\n## Requirements\n- FR-01: The user shall reset the password.\n",
        context="# X\n## Requirements\n- FR-1: The user shall reset the password.\n",
    )
    assert len(a.requirements) == 1 and len(a.requirements[0].sources) == 2 and not a.conflicts


def test_context_labels_set_certainty():
    a = run(context="# X\n## Requirements\n- FR-1: The user shall export data (PROPOSED)\n- FR-2: Fast enough for ten people (ASSUMPTION)\n")
    assert [r.certainty for r in a.requirements] == [Certainty.PROPOSED, Certainty.ASSUMPTION]


# Technologies


def test_versions_and_status():
    t = tech(run(architecture="# X\n## Stack\n- Python 3.12\n- We will not use MongoDB\n- Redis may be added later\n"))
    assert t["Python"].version == "3.12"
    assert t["MongoDB"].ruled_out
    assert t["Redis"].certainty == Certainty.PROPOSED


def test_installed_label_counts_even_when_another_document_is_quoted():
    a = run(
        architecture="# X\n## Stack\n- Node.js 22\n",
        context="# X\n## Technology stack\n\n| Technology | Status |\n|---|---|\n| Node.js | CONFIRMED, ALREADY INSTALLED |\n| Redis | CONFIRMED, NOT YET INSTALLED |\n",
    )
    assert (tech(a)["Node.js"].installed, tech(a)["Redis"].installed) == (True, False)


def test_common_words_are_not_technologies():
    a = run(architecture="# X\n## Overview\nWe react to rust and go home. Express your opinion in 3 steps. Unity is strength. Plan C is ready.\n")
    assert a.technologies == []


def test_ambiguous_names_count_in_a_technology_section():
    t = tech(run(architecture="# X\n## Technology stack\n- Backend: Go with Flask\n"))
    assert {"Go", "Flask"} <= t.keys()


def test_longer_name_wins():
    assert tech(run(architecture="# X\n## Stack\n- React Native\n")).keys() == {"React Native"}


@pytest.mark.parametrize("text", ["PostgreSQL 16 GB of memory", "PostgreSQL 200 users"])
def test_quantities_are_not_versions(text):
    assert tech(run(architecture=f"# X\n## Stack\n- {text}\n"))["PostgreSQL"].version == ""


def test_unfamiliar_technology_in_a_table_is_kept():
    t = tech(run(architecture="# X\n## Technology stack\n\n| Layer | Technology |\n|---|---|\n| Storage | FooStore |\n"))
    assert t["FooStore"].category == "Storage" and not t["FooStore"].recognized


# Tests


def test_no_test_is_ever_reported_as_passed_or_failed():
    a = run(
        testing="# T\n## Unit tests\n\n| ID | Description | Expected result | Status |\n|---|---|---|---|\n"
        "| TC-1 | Login works | Home page opens | PASSED |\n"
    )
    assert a.tests[0].status == TestStatus.NOT_IMPLEMENTED
    assert a.tests[0].claimed_status == "PASSED"


def test_the_four_forms_of_tests():
    a = run(
        testing="# T\n## Unit tests\n- Adding two numbers gives their sum\n"
        "## Manual checks\n- The colors look right on screen\n"
        "## Integration tests\n- Payment works, requires a Stripe sandbox account\n"
        "## Existing\n```python\ndef test_add():\n    assert add(1, 1) == 2\n```\n"
    )
    assert [(t.nature, t.status) for t in a.tests] == [
        (TestNature.SPECIFICATION, TestStatus.NOT_IMPLEMENTED),
        (TestNature.MANUAL, TestStatus.MANUAL),
        (TestNature.EXTERNAL, TestStatus.BLOCKED),
        (TestNature.EXECUTABLE, TestStatus.NOT_RUN),
    ]


def test_heading_style_test_fields():
    a = run(
        architecture="# X\n## Requirements\n- FR-1: The user shall log in.\n",
        testing="# T\n## Tests\n### TC-1: Login\n**Requirement:** FR-1\n**Steps:** Type the name.\n**Expected result:** Home opens\nwithin a second\n**Type:** Integration\n",
    )
    t = a.tests[0]
    assert (t.steps, t.expected, t.category) == ("Type the name.", "Home opens within a second", "integration")
    assert (t.requirement_ids, t.link_certainty) == (["FR-1"], Certainty.DOCUMENTED)


def test_links_found_by_wording_are_marked_as_suggestions():
    a = run(
        architecture="# X\n## Requirements\n- The operator shall export monthly invoices.\n",
        testing="# T\n## Tests\n- Export monthly invoices to a file\n- Rotate the antenna slowly\n",
    )
    assert (a.tests[0].requirement_ids, a.tests[0].link_certainty) == (["AUTO-001"], Certainty.INFERRED)
    assert a.tests[1].requirement_ids == []


def test_reference_to_a_missing_requirement_is_a_gap():
    a = run(architecture="# X\n## Requirements\n- FR-1: The user shall log in.\n", testing="# T\n## Tests\n### TC-1: Old\nRequirement: FR-99\n")
    assert a.tests[0].unknown_requirement_ids == ["FR-99"]
    assert any("FR-99" in g.message for g in a.gaps)


# Disagreements


def conflict_keys(**documents):
    return [c.key for c in run(**documents).conflicts]


def test_different_versions_conflict_but_less_exact_ones_do_not():
    assert conflict_keys(architecture="# X\n## Stack\n- Python 3.10\n", context="# X\n## Stack\n- Python 3.12\n") == ["version:python"]
    assert conflict_keys(architecture="# X\n## Stack\n- Python 3\n", context="# X\n## Stack\n- Python 3.12\n") == []


def test_different_database_conflicts_unless_one_is_shared():
    assert conflict_keys(architecture="# X\nWe store data in PostgreSQL.", context="# X\nWe store data in MySQL.") == [
        "choice:relational database"
    ]
    assert conflict_keys(architecture="# X\nWe use PostgreSQL.", context="# X\nWe use PostgreSQL and SQLite.") == []


def test_proposals_do_not_conflict():
    assert conflict_keys(architecture="# X\nWe use PostgreSQL.", context="# X\nWe could consider MySQL.") == []


def test_use_and_do_not_use_conflict():
    assert conflict_keys(architecture="# X\nWe use Redis.", context="# X\nWe will not use Redis.") == ["use:redis"]


def test_different_numbers_conflict_with_and_without_ids():
    first, second = "The page shall load within 2 seconds.", "The page shall load within 5 seconds."
    a = run(architecture=f"# X\n## Requirements\n- FR-1: {first}\n", context=f"# X\n## Requirements\n- FR-1: {second}\n")
    assert [(c.key, c.important) for c in a.conflicts] == [("requirement:FR1", True)]
    b = run(architecture=f"# X\n## Requirements\n- {first}\n", context=f"# X\n## Requirements\n- {second}\n")
    assert len(b.requirements) == 2 and len(b.conflicts) == 1
    assert [r.text for r in apply_answers(b, {b.conflicts[0].key: second}).requirements] == [second]


def test_opposite_meaning_conflicts():
    a = run(
        architecture="# X\n## Requirements\n- FR-1: The device shall store personal data.\n",
        context="# X\n## Requirements\n- FR-1: The device shall not store personal data.\n",
    )
    assert len(a.conflicts) == 1


def test_answers_change_a_copy_only():
    a = run(architecture="# X\nWe store data in PostgreSQL 16.", context="# X\nWe store data in MySQL.")
    key = a.conflicts[0].key
    chosen = apply_answers(a, {key: "MySQL"})
    assert tech(chosen)["PostgreSQL"].ruled_out and not tech(chosen)["MySQL"].ruled_out
    assert chosen.open_conflicts == []
    assert not tech(a)["PostgreSQL"].ruled_out
    both = apply_answers(a, {key: KEEP_ALL})
    assert not any(t.ruled_out for t in both.technologies) and both.open_conflicts == []
    assert apply_answers(a, {key: "Oracle"}).open_conflicts  # not one of the options


# Whole project


def test_modules_topics_name_and_gaps():
    a = run(
        architecture="# Parcel Robot Architecture\n## Overview\nA robot that moves parcels.\n## Modules\n"
        "- Navigator: Plans the route of the robot.\n- Motor Driver: Follows commands from the Navigator.\n"
        "## Open points\n- Battery supplier: TBD\n"
    )
    assert (a.name, a.name_certainty) == ("Parcel Robot", Certainty.INFERRED)
    assert [(m.name, m.mentions) for m in a.modules] == [("Navigator", []), ("Motor Driver", ["Navigator"])]
    assert next(t for t in a.topics if t.key == "overview").excerpts[0].text == "A robot that moves parcels."
    messages = " ".join(g.message for g in a.gaps)
    assert "No testing file" in messages and "Battery supplier" in messages and "No requirements" in messages


def test_a_document_without_structure_does_not_crash():
    a = run(context="just one line of text")
    assert a.name == "Untitled project" and a.requirements == [] and a.gaps


# Problems found by analyzing this project's own specification


def test_questions_are_not_requirements_and_lists_keep_their_lead_in():
    a = run(
        architecture="# X\n## Design\nWhat should the user do when it fails?\n\nThe app must support:\n\n- Dark colors\n- Is it fast?\n\nOther text.\n\n- Loose item\n"
    )
    assert [(r.text, r.certainty) for r in a.requirements] == [("The app must support: Dark colors", Certainty.DOCUMENTED)]


def test_list_letters_are_not_the_c_language():
    assert tech(run(architecture="# X\n## Technology stack\nC. Potentially useful tools\n")) == {}
    assert "C" in tech(run(architecture="# X\n## Design\nThe firmware is written in C.\n"))


def test_general_text_about_testing_is_not_a_test():
    a = run(architecture="# X\n## Testing engine\n- Capture logs and errors\n## Unit tests\n- Parser rejects empty input\n")
    assert [t.title for t in a.tests] == ["Parser rejects empty input"]


def test_similar_requirements_are_not_merged():
    a = run(architecture="# X\n## Design\nThe app should have:\n\n- Clear status messages\n- Clear error messages\n- Clear error messages\n")
    assert [r.text for r in a.requirements] == [
        "The app should have: Clear status messages",
        "The app should have: Clear error messages",
    ]
