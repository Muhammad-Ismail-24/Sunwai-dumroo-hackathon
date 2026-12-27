"""The three pure work checks and the hidden test grading allowance."""

from datetime import UTC, datetime

import pytest

from trust_world import FEE_FACTS, FEE_TEXT, WIRE_FACTS, WIRE_TEXT
from sunwai import config, priority
from sunwai.contracts import Category, Complaint, Resolution
from sunwai.network import verify

WIRE = Complaint(id="C-1", text=WIRE_TEXT, submitted_at=datetime.now(UTC))
FEE = Complaint(id="C-2", text=FEE_TEXT, submitted_at=datetime.now(UTC))


def changed(**values):
    return WIRE_FACTS.model_copy(update=values)


@pytest.mark.parametrize("evidence, passed", [
    ("exposed live wire", True), ("  EXPOSED \n live   wire ", True),
    ("sparking cable", False), ("", False), ("   ", False)])
def test_quote_must_be_in_the_complaint(evidence: str, passed: bool) -> None:
    for truth in (None, WIRE_FACTS):
        assert verify.check_facts(WIRE, changed(evidence=evidence), truth).passed is passed


def test_only_a_known_answer_is_full_proof() -> None:
    assert not verify.check_facts(WIRE, WIRE_FACTS, None).full_proof
    assert verify.check_facts(WIRE, WIRE_FACTS, WIRE_FACTS).full_proof


def test_lazy_reading_with_a_real_quote_passes_on_a_real_complaint() -> None:
    lazy = changed(category=Category.OTHER, life_or_safety_risk=False, people_affected=None)
    assert verify.check_facts(WIRE, lazy, None).passed
    assert not verify.check_facts(WIRE, lazy, WIRE_FACTS).passed


@pytest.mark.parametrize("change, passed", [
    ({}, True),
    ({"life_or_safety_risk": False}, False),
    ({"category": Category.OTHER}, True),
    ({"property_risk": True}, True),
    ({"deadline_hours": 48}, True),
    ({"people_affected": 100}, True),
    ({"category": Category.OTHER, "property_risk": True}, False),
    ({"deadline_hours": 48, "people_affected": None}, False),
    ({"deadline_hours": 49, "people_affected": 99, "category": Category.OTHER}, True),
])
def test_grading_allows_one_small_slip_but_never_the_safety_flag(change, passed) -> None:
    assert verify.check_facts(WIRE, changed(**change), WIRE_FACTS).passed is passed


def test_unknown_people_and_a_tiny_group_are_the_same_band() -> None:
    wrong_category = FEE_FACTS.model_copy(update={"category": Category.IT, "people_affected": 4})
    assert verify.check_facts(FEE, wrong_category, FEE_FACTS).passed


def test_safety_net_flags_danger_words_and_reported_risks() -> None:
    assert verify.check_facts(WIRE, changed(life_or_safety_risk=False), None).needs_human
    assert verify.check_facts(WIRE, WIRE_FACTS, None).needs_human
    assert not verify.check_facts(FEE, FEE_FACTS, None).needs_human


@pytest.mark.parametrize("text, flagged", [
    # Words from the first list, with their endings, must keep working.
    ("He harassed me", True), ("This is harassment", True), ("They were THREATENING us", True),
    ("Two injuries last week", True), ("The roof is collapsing", True), ("I am thinking of self-harm", True),
    # General terms added later.
    ("It sparks at night", True), ("The pipe is leaking", True), ("An electrical fault", True),
    ("A burning   smell", True), ("Someone has fallen", True), ("There is broken\nglass", True),
    ("He hit me", True), ("A man keeps following me", True), ("The blocked exit", True),
    ("She fainted and was unconscious", True), ("Two railings are loose", True),
    # A longer word that merely starts or ends like a danger word is not a match.
    ("The bonfire was fun", False), ("The wireless is slow", False), ("I use a gasket", False),
    ("A waterfall poster", False), ("The hit menu is empty", False), ("She fellowships here", False)])
def test_danger_words_match_whole_words_and_common_endings(text: str, flagged: bool) -> None:
    complaint = Complaint(id="C-3", text=text, submitted_at=datetime.now(UTC))
    facts = FEE_FACTS.model_copy(update={"evidence": text})
    assert verify.check_facts(complaint, facts, None).needs_human is flagged


def test_priority_is_recalculated() -> None:
    right = priority.score(WIRE_FACTS, 6)
    result = verify.check_priority(WIRE_FACTS, 6, right)
    assert result.passed and result.full_proof
    for change in ({"score": right.score + 1}, {"level": "low"}, {"factors": right.factors[1:]}):
        assert not verify.check_priority(WIRE_FACTS, 6, right.model_copy(update=change)).passed
    assert not verify.check_priority(WIRE_FACTS, 5, right).passed


@pytest.mark.parametrize("category", list(Category))
def test_department_must_match_the_table(category: Category) -> None:
    facts = FEE_FACTS.model_copy(update={"category": category})
    right = Resolution(department=config.DEPARTMENTS[category.value], action="Do it")
    assert verify.check_resolution(facts, right).passed
    assert not verify.check_resolution(facts, right.model_copy(update={"department": "Library"})).passed
    assert not verify.check_resolution(facts, right.model_copy(update={"action": "  "})).passed
