"""Shared models. The single source of truth for data shapes."""
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Skill(str, Enum):
    READ = "read"
    PRIORITISE = "prioritise"
    RESOLVE = "resolve"


class Permission(str, Enum):
    READ_COMPLAINT = "read_complaint"
    SEARCH_NETWORK = "search_network"
    WRITE_FACTS = "write_facts"
    WRITE_SCORE = "write_score"
    PROPOSE_ACTION = "propose_action"


class AgentStatus(str, Enum):
    PROBATION = "probation"
    ACTIVE = "active"
    PAUSED = "paused"
    SUSPENDED = "suspended"


class Category(str, Enum):
    EXAM = "exam"
    SCHEDULE = "schedule"
    FACILITIES = "facilities"
    FEES = "fees"
    IT = "it"
    CONDUCT = "conduct"
    OTHER = "other"


class ComplaintStatus(str, Enum):
    NEW = "new"
    IN_PROGRESS = "in_progress"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    ESCALATED = "escalated"


class StepStatus(str, Enum):
    ASSIGNED = "assigned"
    VERIFIED = "verified"
    REJECTED = "rejected"
    ERROR = "error"
    DISCARDED = "discarded"
    RECALLED = "recalled"


class MessageType(str, Enum):
    REGISTER = "register"
    SEARCH = "search"
    ASSIGN = "assign"
    SUBMIT = "submit"
    REVIEW = "review"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentProfile(Model):
    id: str
    name: str
    owner_id: str
    skills: list[Skill]
    permissions: list[Permission]
    description: str
    public_key: str
    owner_signature: str = ""


class Envelope(Model):
    """Every message to the network. The signature covers all other fields."""
    sender_id: str
    type: MessageType
    payload: dict[str, Any]
    nonce: str
    timestamp: datetime
    signature: str = ""


class Complaint(Model):
    """What an agent may see. It never says if this is a hidden test."""
    id: str
    text: str
    submitted_at: datetime


class Facts(Model):
    category: Category
    summary: str
    life_or_safety_risk: bool
    property_risk: bool
    deadline_hours: int | None = Field(default=None, ge=0)
    people_affected: int | None = Field(default=None, ge=0)
    evidence: str


class PriorityFactor(Model):
    name: str
    points: int
    reason: str


class PriorityResult(Model):
    score: int
    level: str
    factors: list[PriorityFactor]


class Resolution(Model):
    department: str
    action: str


class Task(Model):
    """What an agent receives. Later steps also get the earlier results."""
    step_id: str
    job_id: str
    skill: Skill
    complaint: Complaint
    waiting_days: int = 0
    facts: Facts | None = None
    priority: PriorityResult | None = None


class Candidate(Model):
    agent_id: str
    name: str
    owner_id: str
    reputation: float
    active_jobs: int
    rank_score: float
    fair_chance: bool = False
    reason: str


class Excluded(Model):
    agent_id: str
    reason: str


class TrustReceipt(Model):
    """Why this agent was chosen and why the others were not."""
    id: str
    job_id: str
    skill: Skill
    requested_by: str
    candidates: list[Candidate]
    excluded: list[Excluded]
    chosen_id: str | None = None
    explanation: str = ""


class CheckResult(Model):
    passed: bool
    full_proof: bool
    needs_human: bool = False
    reason: str


class Review(Model):
    job_id: str
    reviewer_id: str
    subject_id: str
    stars: int = Field(ge=1, le=5)
    comment: str = ""


class NetworkReply(Model):
    ok: bool
    reason: str
    data: dict[str, Any] = Field(default_factory=dict)


class AttackStep(Model):
    tried: str
    response: str
    blocked: bool


class AttackReport(Model):
    attack: str
    attacker_id: str
    steps: list[AttackStep]
    reputation_before: float | None
    reputation_after: float | None
    victim_reputation_before: float | None = None
    victim_reputation_after: float | None = None
    got_through: list[str] = Field(default_factory=list)
    summary: str
