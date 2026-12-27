"""Pure checks on finished work. Nothing here reads the database."""

import re

from .. import config, priority
from ..contracts import CheckResult, Complaint, Facts, PriorityResult, Resolution


def _simplify(text: str) -> str:
    return " ".join(text.split()).casefold()


def _word_forms(word: str) -> list[str]:
    """A danger word plus its common endings: spark, sparks, sparking and so on."""
    forms = [word] + [word + ending for ending in config.DANGER_WORD_ENDINGS]
    if word.endswith("e"):
        forms.append(word[:-1] + "ing")
    if word.endswith("y"):
        forms.append(word[:-1] + "ies")
    return forms


def _has_danger_word(text: str) -> bool:
    """True if a danger word appears as a whole word, so 'wires' counts but 'wireless' does not."""
    forms = [re.escape(form) for word in config.DANGER_WORDS for form in _word_forms(word)]
    return re.search(rf"\b({'|'.join(forms)})\b", _simplify(text)) is not None


def _is_close(hours: int | None) -> bool:
    return hours is not None and hours <= config.DEADLINE_HOURS


def _people_points(people: int | None) -> int:
    return max((points for minimum, points in config.PEOPLE_BANDS if (people or 0) >= minimum), default=0)


def _small_mistakes(facts: Facts, truth: Facts) -> list[str]:
    """Name the less serious fields that are wrong."""
    checks = {
        "category": facts.category == truth.category,
        "property risk": facts.property_risk == truth.property_risk,
        "deadline": _is_close(facts.deadline_hours) == _is_close(truth.deadline_hours),
        "people affected": _people_points(facts.people_affected) == _people_points(truth.people_affected),
    }
    return [name for name, correct in checks.items() if not correct]


def mistakes(facts: Facts, truth: Facts) -> list[str]:
    """Name every field that is wrong, without allowing any slip. Only for reports."""
    safety = ["safety risk"] if facts.life_or_safety_risk != truth.life_or_safety_risk else []
    return safety + _small_mistakes(facts, truth)


def _grade(facts: Facts, truth: Facts) -> tuple[bool, str]:
    """Compare a reading with the known answer. One small slip is allowed."""
    if facts.life_or_safety_risk != truth.life_or_safety_risk:
        return False, "The safety risk was read wrongly."
    mistakes = _small_mistakes(facts, truth)
    if len(mistakes) > config.HIDDEN_TEST_MAX_MINOR_ERRORS:
        return False, f"Too many mistakes: {', '.join(mistakes)}."
    if mistakes:
        return True, f"Matches the known answer, with one small slip: {mistakes[0]}."
    return True, "Matches the known answer."


def check_facts(complaint: Complaint, facts: Facts, truth: Facts | None) -> CheckResult:
    """Check a reading. Truth is given only for hidden tests."""
    needs_human = facts.life_or_safety_risk or _has_danger_word(complaint.text)
    quote = _simplify(facts.evidence)
    if not quote or quote not in _simplify(complaint.text):
        passed, reason = False, "The quoted evidence is not in the complaint."
    elif truth is not None:
        passed, reason = _grade(facts, truth)
    else:
        passed, reason = True, "The quote is real. This does not prove the reading is right."
    return CheckResult(passed=passed, full_proof=truth is not None, needs_human=needs_human, reason=reason)


def check_priority(facts: Facts, waiting_days: int, result: PriorityResult) -> CheckResult:
    """Recalculate the priority and compare every part of it."""
    expected = priority.score(facts, waiting_days)
    if result == expected:
        reason = f"Recalculated and got the same score, {expected.score}."
    else:
        reason = f"The rules give {expected.score} ({expected.level}), not {result.score} ({result.level})."
        if (result.score, result.level) == (expected.score, expected.level):
            reason = "The score is right but the listed factors do not match the rules."
    return CheckResult(passed=result == expected, full_proof=True, reason=reason)


def check_resolution(facts: Facts, result: Resolution) -> CheckResult:
    """Check the department against the table and that an action was written."""
    department = config.DEPARTMENTS[facts.category.value]
    if result.department != department:
        reason = f"A {facts.category.value} complaint goes to {department}, not {result.department}."
        return CheckResult(passed=False, full_proof=True, reason=reason)
    if not result.action.strip():
        return CheckResult(passed=False, full_proof=True, reason="No action was written.")
    return CheckResult(passed=True, full_proof=True, reason=f"{department} is the right department.")
