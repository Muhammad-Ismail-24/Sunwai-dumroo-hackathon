"""Compute priority using the shared scoring rules."""

from .. import priority
from ..contracts import PriorityResult, Skill, Task
from .base import BaseAgent


class Prioritiser(BaseAgent):
    """Apply the deterministic priority score to assigned facts."""

    skill = Skill.PRIORITISE

    def work(self, task: Task) -> PriorityResult:
        """Score the supplied facts and full days waited."""
        if task.facts is None:
            raise ValueError("Prioritiser requires complaint facts")
        return priority.score(task.facts, task.waiting_days)
