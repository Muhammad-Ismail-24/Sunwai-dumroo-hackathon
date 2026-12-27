"""Deterministic scoring based on complaint facts and full days waited."""

from . import config
from .contracts import Facts, PriorityFactor, PriorityResult


def score(facts: Facts, waiting_days: int) -> PriorityResult:
    """Score a complaint and explain every factor that earned points."""
    factors: list[PriorityFactor] = []
    if facts.life_or_safety_risk:
        factors.append(PriorityFactor(
            name="safety", points=config.P_SAFETY, reason="Life or safety is at risk"
        ))
    if facts.property_risk:
        factors.append(PriorityFactor(
            name="property", points=config.P_PROPERTY, reason="Property is at risk"
        ))
    hours = facts.deadline_hours
    if hours is not None and hours <= config.DEADLINE_HOURS:
        factors.append(PriorityFactor(
            name="deadline", points=config.P_DEADLINE,
            reason=f"Deadline in {hours} {'hour' if hours == 1 else 'hours'}",
        ))
    people = facts.people_affected
    if people is not None:
        for minimum, points in reversed(config.PEOPLE_BANDS):
            if people >= minimum:
                factors.append(PriorityFactor(
                    name="people", points=points, reason=f"{people} people affected"
                ))
                break
    if waiting_days > 0:
        factors.append(PriorityFactor(
            name="waiting", points=min(waiting_days * config.P_WAIT_PER_DAY, config.P_WAIT_CAP),
            reason=f"Waiting for {waiting_days} full {'day' if waiting_days == 1 else 'days'}",
        ))
    total = sum(factor.points for factor in factors)
    level = next(level for minimum, level in config.PRIORITY_LEVELS if total >= minimum)
    return PriorityResult(score=total, level=level, factors=factors)
