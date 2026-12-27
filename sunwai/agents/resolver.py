"""Route complaints by category and prepare a draft action."""

from typing import Annotated

from pydantic import StringConstraints

from .. import config, llm
from ..contracts import Category, Model, Resolution, Skill, Task
from .base import BaseAgent, complaint_data

_ACTIONS = {
    Category.EXAM: "Check the exam record and ask the examination team to confirm the correction or next step.",
    Category.SCHEDULE: "Compare the published schedules and ask the academic office to confirm one timetable.",
    Category.FACILITIES: "Ask maintenance to inspect the reported location and secure it if a hazard is present.",
    Category.FEES: "Compare the receipt and account record, then ask Accounts to review any discrepancy.",
    Category.IT: "Ask IT Services to reproduce the issue and report a fix or an interim workaround.",
    Category.CONDUCT: "Ask Student Affairs to contact the student privately, assess safety, and arrange support.",
    Category.OTHER: "Ask Student Affairs to clarify the issue with the student and identify the next step.",
}


class _ActionDraft(Model):
    action: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Resolver(BaseAgent):
    """Choose the department in code and draft an action for human approval."""

    skill = Skill.RESOLVE

    def resolve(self, text: str, category: Category, *, use_fallback: bool = True) -> Resolution:
        """Route the category and draft an action from the complaint text."""
        department = config.DEPARTMENTS[category.value]
        prompt = (
            f"Category: {category.value}. Draft a short, practical first action for a university "
            "staff member to review. Keep it grounded in the report. Do not choose the department, "
            "assign priority, promise an outcome, or claim that an action has already happened. "
            "If the report describes an immediate hazard, suggest securing the area and notifying "
            f"responsible staff promptly.\n\n{complaint_data(text)}"
        )
        try:
            action = llm.ask_json(prompt, _ActionDraft, "resolver").action
        except llm.LLMError:
            if not use_fallback:
                raise
            action = _ACTIONS[category]
        return Resolution(department=department, action=action)

    def work(self, task: Task) -> Resolution:
        """Draft a resolution using only the text and extracted category."""
        if task.facts is None:
            raise ValueError("Resolver requires complaint facts")
        return self.resolve(task.complaint.text, task.facts.category)
