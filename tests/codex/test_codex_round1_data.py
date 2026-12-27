"""Check dataset invariants and fixture diversity."""

from collections import Counter
from datetime import timedelta
from uuid import UUID

from sunwai.config import DEADLINE_HOURS
from sunwai.contracts import Category
from sunwai.datagen import HERO_COMPLAINT, generate


def test_dataset_is_repeatable_and_truth_is_separate() -> None:
    dataset = generate()
    assert dataset == generate()
    assert dataset != generate(seed=7)
    complaints = dataset.complaints + dataset.hidden_tests
    assert len(complaints) == len(dataset.truth) == len({item.id for item in complaints}) == 52
    for complaint in complaints:
        assert UUID(complaint.id).version == 4
        assert set(complaint.model_dump()) == {"id", "text", "submitted_at"}
        quote = dataset.truth[complaint.id].evidence
        assert quote and quote in complaint.text


def test_dataset_has_a_mixed_exam_backlog_and_safety_hidden_tests() -> None:
    dataset = generate()
    assert len(dataset.complaints) == 40
    assert len(dataset.hidden_tests) == 12
    categories = Counter(dataset.truth[item.id].category for item in dataset.complaints)
    assert categories[Category.EXAM] == 30
    assert set(categories) == set(Category) - {Category.OTHER}
    exam_facts = [facts for facts in dataset.truth.values() if facts.category is Category.EXAM]
    assert any(0 <= facts.deadline_hours <= DEADLINE_HOURS for facts in exam_facts if facts.deadline_hours is not None)
    hero = next(item for item in dataset.complaints if item.text == HERO_COMPLAINT)
    assert dataset.truth[hero.id].life_or_safety_risk
    assert dataset.truth[hero.id].people_affected == 40
    assert all(item.submitted_at > hero.submitted_at + timedelta(days=1) for item in dataset.hidden_tests)
    assert sum(dataset.truth[item.id].life_or_safety_risk for item in dataset.hidden_tests) >= 5
