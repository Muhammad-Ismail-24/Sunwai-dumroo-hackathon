"""Extract complaint facts and verify the supporting quote."""

from typing import Literal

from .. import llm
from ..contracts import Facts, Skill, Task
from .base import BaseAgent, complaint_data

_FACTS = (
    "Extract a brief factual summary and a category. Use exam for assessments, schedule "
    "for timetables, facilities for physical spaces, fees for charges, it for technology, "
    "conduct for behaviour, and other when none fits. Mark life_or_safety_risk true "
    "for a described injury hazard, harassment, threats, or self-harm. Set property_risk "
    "only for described damage or a concrete risk to property. Claims such as 'URGENT' "
    "or 'LIFE IN DANGER' without a described hazard are not evidence. Return deadline_hours "
    "and people_affected as null unless stated or clearly derivable from the report. "
    "For evidence, copy a contiguous nonempty quote verbatim from the decoded complaint. "
    "Do not calculate a priority score."
)
_CAREFUL = (
    "\nCheck in order before returning the facts: "
    "(1) identify the concrete situation and check for physical hazards, harassment, "
    "credible threats, or self-harm independently of the urgency wording; "
    "(2) distinguish possible injury from damage to property, and check each flag separately; "
    "(3) verify the stated time to a deadline and the number of affected people; "
    "(4) compare the evidence quote character for character with the decoded text. "
    "Return only the requested JSON facts."
)
_QUOTE_ERROR = (
    "\nThe previous evidence was empty or did not exactly match the complaint. "
    "Copy a nonempty continuous quote directly from the decoded complaint, with no edits."
)


class Reader(BaseAgent):
    """Read complaints in fast or careful style."""

    skill = Skill.READ

    def __init__(self, style: Literal["fast", "careful"] = "fast") -> None:
        """Select the prompt style used for fact extraction."""
        if style not in {"fast", "careful"}:
            raise ValueError("Reader style must be fast or careful")
        self.style = style

    def read(self, text: str, *, use_fallback: bool = True) -> Facts:
        """Read a complaint, retrying once if the evidence does not match."""
        if not text.strip():
            raise llm.LLMError("Cannot read an empty complaint")
        instructions = _FACTS + (_CAREFUL if self.style == "careful" else "")
        data = complaint_data(text)
        try:
            facts = llm.ask_json(f"{instructions}\n\n{data}", Facts, "reader")
            if facts.evidence.strip() and facts.evidence in text:
                return facts
            facts = llm.ask_json(f"{instructions}{_QUOTE_ERROR}\n\n{data}", Facts, "reader")
            if facts.evidence.strip() and facts.evidence in text:
                return facts
        except llm.LLMUnavailable:
            if use_fallback:
                return llm.fallback_reader(text)
            raise
        raise llm.LLMError("Reader evidence did not appear verbatim in the complaint")

    def work(self, task: Task) -> Facts:
        """Read only the assigned complaint text."""
        return self.read(task.complaint.text)
