"""Verify scoring thresholds and category independence."""

import pytest

from sunwai.contracts import Category, Facts
from sunwai.priority import score


def _facts(**changes: object) -> Facts:
    values = {
        "category": Category.OTHER,
        "summary": "A complaint",
        "life_or_safety_risk": False,
        "property_risk": False,
        "evidence": "A complaint",
    }
    return Facts.model_validate(values | changes)


@pytest.mark.parametrize(
    ("changes", "waiting", "points", "name", "level"),
    [
        ({"life_or_safety_risk": True}, 0, 50, "safety", "urgent"),
        ({"property_risk": True}, 0, 25, "property", "normal"),
        ({"deadline_hours": 0}, 0, 20, "deadline", "normal"),
        ({"deadline_hours": 48}, 0, 20, "deadline", "normal"),
        ({"people_affected": 5}, 0, 5, "people", "low"),
        ({"people_affected": 19}, 0, 5, "people", "low"),
        ({"people_affected": 20}, 0, 10, "people", "low"),
        ({"people_affected": 99}, 0, 10, "people", "low"),
        ({"people_affected": 100}, 0, 15, "people", "normal"),
        ({}, 1, 2, "waiting", "low"),
        ({}, 9, 18, "waiting", "normal"),
        ({}, 10, 20, "waiting", "normal"),
        ({}, 30, 20, "waiting", "normal"),
    ],
)
def test_priority_factors(
    changes: dict[str, object], waiting: int, points: int, name: str, level: str
) -> None:
    result = score(_facts(**changes), waiting)
    assert (result.score, result.level) == (points, level)
    factor, = result.factors
    assert (factor.name, factor.points) == (name, points)
    assert factor.reason.strip()


@pytest.mark.parametrize("changes", [{}, {"deadline_hours": 49}, {"people_affected": 4}])
def test_priority_ignores_unknown_and_out_of_band_values(changes: dict[str, object]) -> None:
    result = score(_facts(**changes), 0)
    assert (result.score, result.level, result.factors) == (0, "low", [])


def test_priority_combines_factors_without_using_category() -> None:
    facts = _facts(deadline_hours=24, people_affected=20)
    expected = score(facts, 0)
    assert (expected.score, expected.level) == (30, "high")
    assert [factor.points for factor in expected.factors] == [20, 10]
    assert expected.factors[0].reason == "Deadline in 24 hours"
    for category in Category:
        assert score(facts.model_copy(update={"category": category}), 0) == expected
