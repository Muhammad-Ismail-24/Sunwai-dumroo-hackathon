# 03 Contracts

Step 0 copies the block below into `sunwai/contracts.py` **unchanged**. Do not rename fields.

```python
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
```

## Function signatures
```python
# db.py
def connect() -> sqlite3.Connection         # for the current thread's database
def write() -> ContextManager[sqlite3.Connection]   # lock, commit or roll back
def use_database(path: Path) -> ContextManager[None]
def create_schema() -> None                 # drops and recreates; no data

# commands/*.py: each file has this one function
def add_commands(subparsers) -> None        # use set_defaults(func=...)

# clock.py
def now() -> datetime                       # timezone-aware UTC plus the demo offset
def advance(hours: float) -> None

# eventlog.py
def log(kind: str, reason: str, *, agent_id=None, complaint_id=None, job_id=None, data=None) -> None
def recent(limit: int = 100, after_id: int = 0) -> list[dict]

# priority.py: pure, no I/O
def score(facts: Facts, waiting_days: int) -> PriorityResult

# datagen.py: pure, writes nothing
@dataclass
class Dataset:
    complaints: list[Complaint]
    hidden_tests: list[Complaint]
    truth: dict[str, Facts]                  # by complaint id, for both lists
def generate(seed: int = 42) -> Dataset

# llm.py
class LLMError(Exception): ...
def ask_json(prompt: str, schema: type[BaseModel], cache_key: str) -> BaseModel

# agents/base.py
class BaseAgent:
    skill: Skill
    def work(self, task: Task) -> BaseModel          # Facts, PriorityResult or Resolution
    def choose_partner(self, candidates: list[Candidate]) -> str   # default: the first one
# agents/reader.py: Reader(style="fast" | "careful"); agents/prioritiser.py: Prioritiser(); agents/resolver.py: Resolver()

# network/identity.py
def new_keypair() -> tuple[str, str]                 # private, public, both hex
def sign(envelope: Envelope, private_key: str) -> Envelope
def verify(envelope: Envelope, public_key: str) -> bool

# network/network.py: the only way in
class Network:
    def handle(self, envelope: Envelope) -> NetworkReply

# network/client.py: agents, attacks and tests all use this
class NetworkClient:
    def __init__(self, network: Network, agent_id: str, private_key: str)
    def register(self, profile: AgentProfile) -> NetworkReply
    def search(self, job_id: str, skill: Skill) -> NetworkReply      # data: receipt
    def assign(self, job_id: str, skill: Skill, agent_id: str, receipt_id: str) -> NetworkReply
    def submit(self, step_id: str, result: BaseModel) -> NetworkReply
    def review(self, review: Review) -> NetworkReply

# network/verify.py
def check_facts(complaint: Complaint, facts: Facts, truth: Facts | None) -> CheckResult
def check_priority(facts: Facts, waiting_days: int, result: PriorityResult) -> CheckResult
def check_resolution(facts: Facts, result: Resolution) -> CheckResult

# network/trust.py
def reputation(agent_id: str, skill: Skill) -> float
def apply(agent_id: str, skill: Skill, delta: float, reason: str, job_id: str | None = None) -> float
def punish_dishonesty(agent_id: str, reason: str) -> None

# seed.py
def reset_demo() -> None                     # schema, demo data, owners, six agents
def add_complaint(text: str) -> str          # returns the new id

# pipeline.py
def process(complaint_id: str) -> None
def process_all() -> None
def recall(agent_id: str) -> list[str]               # complaint ids sent back

# control.py
def stop(reason: str) -> None
def resume() -> None
def is_stopped() -> bool
def pause_agent(agent_id: str) -> None
def unpause_agent(agent_id: str) -> None
def approve(complaint_id: str) -> None
def return_for_rework(complaint_id: str, bad_skill: Skill, reason: str) -> None

# alarm.py
def check_forgotten() -> list[str]                   # complaint ids newly flagged

# attacks/*.py
def run() -> AttackReport
```

## Signing
Sign the UTF-8 bytes of `json.dumps(envelope.model_dump(mode="json", exclude={"signature"}), sort_keys=True, separators=(",", ":"))`. The owner signs the profile the same way, excluding `owner_signature`.

## SQLite tables
JSON goes in TEXT columns; times are ISO 8601 UTC text.

| Table | Columns |
|---|---|
| `owners` | id PK, name, public_key, approved, blocked |
| `agents` | id PK, name, owner_id, profile_json, status, status_before_pause, trials_passed, created_at |
| `reputation` | agent_id, skill, score, review_total; PK (agent_id, skill) |
| `reputation_events` | id PK, agent_id, skill, delta, score_after, reason, job_id, created_at |
| `nonces` | sender_id, nonce, seen_at; PK (sender_id, nonce) |
| `complaints` | id PK, text, submitted_at, status, forgotten, needs_human, last_activity_at, facts_json, priority_json, resolution_json |
| `hidden_tests` | complaint_id PK, text, truth_json |
| `jobs` | id PK, complaint_id, is_test, lead_agent_id, status, created_at, finished_at |
| `steps` | id PK, job_id, skill, agent_id, status, result_json, check_json, created_at, finished_at |
| `receipts` | id PK, job_id, skill, receipt_json, created_at |
| `reviews` | id PK, job_id, reviewer_id, subject_id, stars, comment, effect, created_at; UNIQUE (job_id, reviewer_id, subject_id) |
| `events` | id PK autoincrement, created_at, kind, agent_id, complaint_id, job_id, reason, data_json |
| `settings` | key PK, value |

`is_test` and `hidden_tests` must never reach an agent. The dashboard may reveal a test only after it is finished.

## Event kinds
`registered`, `rejected_message`, `search`, `assigned`, `submitted`, `verified`, `failed_check`, `reputation`, `review`, `suspended`, `recalled`, `needs_human`, `approved`, `returned`, `forgotten`, `stopped`, `resumed`, `paused`, `llm_error`, `attack`

## HTTP API
All JSON. Errors use `{"detail": "..."}`.

| Method and path | Does |
|---|---|
| GET `/api/state` | Everything the dashboard needs, below |
| GET `/api/events?after_id=0` | New events, oldest first |
| GET `/api/complaints/{id}` | Complaint, facts, factors, resolution, steps, receipts |
| POST `/api/run` | Process waiting complaints in the background |
| POST `/api/complaints` `{text}` | Add a made-up complaint |
| POST `/api/complaints/{id}/approve` | Human approves |
| POST `/api/complaints/{id}/return` `{bad_skill, reason}` | Human sends it back |
| POST `/api/stop`, `/api/resume` | Global stop |
| POST `/api/agents/{id}/pause`, `/unpause` | One agent |
| POST `/api/attacks/{name}` | `impersonation`, `fake_reviews` or `bad_work`; returns `AttackReport` |
| POST `/api/clock/advance` `{hours}` | Demo time, then checks the alarm |
| POST `/api/reset` | Fresh demo data |

`GET /api/state` returns:
```json
{
  "stopped": false, "running": false, "llm_mode": "offline", "now": "2026-12-28T09:00:00Z",
  "agents": [{"id": "", "name": "", "owner": "", "status": "", "skills": [], "permissions": [],
              "reputation": {"read": 50}, "active_jobs": 0, "description": ""}],
  "complaints": [{"id": "", "text": "", "category": "", "status": "", "score": 0, "level": "",
                  "waiting_days": 0, "forgotten": false, "needs_human": false, "department": ""}],
  "counts": {"new": 0, "in_progress": 0, "awaiting_approval": 0, "approved": 0, "escalated": 0},
  "last_event_id": 0
}
```
Complaints come sorted by score, highest first, with unscored ones last.
