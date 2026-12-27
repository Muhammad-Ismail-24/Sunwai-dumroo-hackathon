"""Jobs and their steps. The front desk and the network share this; agents never see it.

Every difference between a hidden test and a real complaint is kept in this file.
"""

import sqlite3
from datetime import datetime
from uuid import uuid4

from pydantic import BaseModel

from .. import clock, db, eventlog, priority
from ..contracts import (
    AgentStatus,
    CheckResult,
    Complaint,
    ComplaintStatus,
    Facts,
    PriorityResult,
    Skill,
    StepStatus,
    Task,
)
from . import registry

IN_PROGRESS = "in_progress"
FINISHED = "finished"
_EARLIER = {Skill.PRIORITISE: Skill.READ, Skill.RESOLVE: Skill.PRIORITISE}
_RESULT_COLUMN = {
    Skill.READ: "facts_json", Skill.PRIORITISE: "priority_json", Skill.RESOLVE: "resolution_json"}


class NotAllowed(registry.Rejected):
    """This agent may not be given this step."""


def _one(query: str, *values: str) -> sqlite3.Row | None:
    return db.connect().execute(query, values).fetchone()


# The stop button

def is_stopped() -> bool:
    """True while a human has stopped all work."""
    row = _one("SELECT value FROM settings WHERE key = 'stopped'")
    return row is not None and row["value"] == "1"


def set_stopped(stopped: bool) -> None:
    """Set the flag behind the stop button. Stopping also discards every step still being worked on."""
    with db.write() as connection:
        _save_setting("stopped", "1" if stopped else "0")
        if stopped:
            connection.execute("UPDATE steps SET status = ?, finished_at = ? WHERE status = ?", (
                StepStatus.DISCARDED.value, clock.now().isoformat(), StepStatus.ASSIGNED.value))


def _save_setting(key: str, value: str) -> None:
    with db.write() as connection:
        connection.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))


# Jobs

def add_hidden_test(complaint: Complaint, truth: Facts) -> None:
    """Store a complaint with a known answer. Its date is kept so it looks the same every time."""
    with db.write() as connection:
        connection.execute(
            "INSERT INTO hidden_tests (complaint_id, text, truth_json) VALUES (?, ?, ?)",
            (complaint.id, complaint.text, truth.model_dump_json()))
        _save_setting(f"submitted_at:{complaint.id}", complaint.submitted_at.isoformat())


def open_job(complaint_id: str, is_test: bool = False) -> str:
    """Start a job for a complaint and return its id. The id does not show if it is a test."""
    job_id = f"job-{uuid4().hex[:12]}"
    with db.write() as connection:
        connection.execute(
            "INSERT INTO jobs (id, complaint_id, is_test, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (job_id, complaint_id, int(is_test), IN_PROGRESS, clock.now().isoformat()))
    return job_id


def unfinished_job(complaint_id: str) -> str:
    """The job already open for a complaint, or a new one."""
    row = _one("SELECT id FROM jobs WHERE complaint_id = ? AND is_test = 0 AND status = ?",
               complaint_id, IN_PROGRESS)
    return row["id"] if row else open_job(complaint_id)


def close_job(job_id: str) -> None:
    """Close a job, so that no agent can do anything more on it."""
    with db.write() as connection:
        connection.execute("UPDATE jobs SET status = ?, finished_at = ? WHERE id = ?",
                           (FINISHED, clock.now().isoformat(), job_id))


def close_tests() -> None:
    """Close hidden tests that were left open so that nobody could spot them."""
    with db.write() as connection:
        connection.execute("UPDATE jobs SET status = ?, finished_at = ? WHERE is_test = 1 AND status = ?",
                           (FINISHED, clock.now().isoformat(), IN_PROGRESS))


def get_job(job_id: str) -> sqlite3.Row | None:
    """Look up one job."""
    return _one("SELECT * FROM jobs WHERE id = ?", job_id)


def get_step(step_id: str) -> sqlite3.Row | None:
    """Look up one step."""
    return _one("SELECT * FROM steps WHERE id = ?", step_id)


def _live_step(job_id: str, skill: Skill) -> sqlite3.Row | None:
    """The step for this skill that is being worked on or was accepted."""
    return _one("SELECT * FROM steps WHERE job_id = ? AND skill = ? "
                "AND status IN ('assigned', 'verified')", job_id, skill.value)


def is_leading(job_id: str, agent_id: str) -> bool:
    """True if this agent is the job's current reader and the job is still open."""
    job, step = get_job(job_id), _live_step(job_id, Skill.READ)
    return (job is not None and job["status"] == IN_PROGRESS
            and step is not None and step["agent_id"] == agent_id)


def is_accepted(job_id: str, skill: Skill) -> bool:
    """True if the work for this skill was checked and accepted."""
    step = _live_step(job_id, skill)
    return step is not None and step["status"] == StepStatus.VERIFIED.value


def had_error(job_id: str, skill: Skill, agent_id: str) -> bool:
    """True if this agent already tried this step and its tools failed."""
    return _one("SELECT 1 FROM steps WHERE job_id = ? AND skill = ? AND agent_id = ? "
                "AND status = 'error'", job_id, skill.value, agent_id) is not None


def was_fully_checked(job_id: str, agent_id: str) -> bool:
    """True if the check on this agent's accepted step proves the work right, not just plausible."""
    row = _one("SELECT check_json FROM steps WHERE job_id = ? AND agent_id = ? AND status = 'verified'",
               job_id, agent_id)
    return CheckResult.model_validate_json(row["check_json"]).full_proof


def tests_passed(agent_id: str) -> int:
    """How many hidden tests an agent has passed, counting its trials."""
    return _one("SELECT COUNT(*) AS total FROM steps JOIN jobs ON jobs.id = steps.job_id "
                "WHERE jobs.is_test = 1 AND steps.agent_id = ? AND steps.status = 'verified'",
                agent_id)["total"]


def is_working_on(job_id: str, agent_id: str) -> bool:
    """True if this agent holds a step on the job, or had one accepted."""
    return _one("SELECT 1 FROM steps WHERE job_id = ? AND agent_id = ? "
                "AND status IN ('assigned', 'verified')", job_id, agent_id) is not None


def is_complete(job_id: str) -> bool:
    """True if the job is finished and every skill has an accepted step."""
    job = get_job(job_id)
    return job["status"] == FINISHED and set(verified_workers(job_id).values()) == set(Skill)


def verified_workers(job_id: str) -> dict[str, Skill]:
    """The agents whose work on this job was accepted, with the skill each one used."""
    rows = db.connect().execute(
        "SELECT agent_id, skill FROM steps WHERE job_id = ? AND status = 'verified'", (job_id,))
    return {row["agent_id"]: Skill(row["skill"]) for row in rows}


def active_jobs(agent_id: str) -> int:
    """How many steps an agent is holding right now."""
    return _one("SELECT COUNT(*) AS total FROM steps JOIN jobs ON jobs.id = steps.job_id "
                "WHERE steps.agent_id = ? AND steps.status = 'assigned' AND jobs.status = ?",
                agent_id, IN_PROGRESS)["total"]


# Giving out steps

def why_not(agent: registry.Agent, job_id: str, skill: Skill, is_trial: bool = False) -> str | None:
    """The reason this agent cannot take this step, or None if it can."""
    if skill not in agent.profile.skills:
        return f"does not have the skill '{skill.value}'"
    missing = registry.missing_permission(agent, skill)
    if missing:
        return f"does not have the permission '{missing.value}'"
    if agent.status is not AgentStatus.ACTIVE and not is_trial:
        return f"is not active ({agent.status.value})"
    if _one("SELECT 1 FROM steps WHERE job_id = ? AND skill = ? AND agent_id = ? "
            "AND status = 'rejected'", job_id, skill.value, agent.id):
        return "already failed this step"
    return _owner_conflict(agent, job_id)


def _owner_conflict(agent: registry.Agent, job_id: str) -> str | None:
    rows = db.connect().execute(
        "SELECT agent_id FROM steps WHERE job_id = ? AND status IN ('assigned', 'verified') "
        "ORDER BY created_at", (job_id,))
    for row in rows:
        if row["agent_id"] == agent.id:
            return "is already working on this job"
        partner = registry.get_agent(row["agent_id"])
        if partner.owner_id == agent.owner_id:
            return f"has the same owner as {partner.name}, who is already on this job"
    return None


def assign_step(job_id: str, skill: Skill, agent_id: str) -> str:
    """Give a step to an agent and return the step id. Raises NotAllowed with the reason."""
    with db.write() as connection:
        job, agent = get_job(job_id), registry.get_agent(agent_id)
        if job is None or job["status"] != IN_PROGRESS or agent is None:
            raise NotAllowed("There is no such open job or agent.")
        _check_assignable(job, skill, agent)
        step_id, now = f"step-{uuid4().hex[:12]}", clock.now().isoformat()
        connection.execute(
            "INSERT INTO steps (id, job_id, skill, agent_id, status, created_at) "
            "VALUES (?, ?, ?, ?, 'assigned', ?)", (step_id, job_id, skill.value, agent_id, now))
        if skill is Skill.READ:
            connection.execute("UPDATE jobs SET lead_agent_id = ? WHERE id = ?", (agent_id, job_id))
        if not job["is_test"]:
            connection.execute(
                "UPDATE complaints SET status = ?, last_activity_at = ? WHERE id = ?",
                (ComplaintStatus.IN_PROGRESS.value, now, job["complaint_id"]))
        eventlog.log("assigned", f"{agent.name} was given the {skill.value} step",
                     agent_id=agent_id, complaint_id=job["complaint_id"], job_id=job_id,
                     data={"step_id": step_id, "skill": skill.value})
    return step_id


def _check_assignable(job: sqlite3.Row, skill: Skill, agent: registry.Agent) -> None:
    """Raise NotAllowed if the step is taken, out of order, or not for this agent."""
    if _live_step(job["id"], skill):
        raise NotAllowed("This step is already taken.")
    # A trial is a hidden test given to a newcomer. Its earlier steps are already filled in.
    is_trial = bool(job["is_test"]) and agent.status is AgentStatus.PROBATION
    reason = why_not(agent, job["id"], skill, is_trial)
    if reason:
        raise NotAllowed(f"{agent.name} {reason}.")
    earlier = _EARLIER.get(skill)
    if earlier and not is_trial:
        step = _live_step(job["id"], earlier)
        if step is None or step["status"] != StepStatus.VERIFIED.value:
            raise NotAllowed("The earlier step has not been accepted yet.")


# What the agent sees, and what its work is checked against

def known_answer(job: sqlite3.Row) -> Facts | None:
    """The truth for a hidden test. Always None for a real complaint."""
    if not job["is_test"]:
        return None
    row = _one("SELECT truth_json FROM hidden_tests WHERE complaint_id = ?", job["complaint_id"])
    return Facts.model_validate_json(row["truth_json"])


def _complaint(job: sqlite3.Row) -> Complaint:
    if job["is_test"]:
        row = _one("SELECT text FROM hidden_tests WHERE complaint_id = ?", job["complaint_id"])
        date = _one("SELECT value FROM settings WHERE key = ?",
                    f"submitted_at:{job['complaint_id']}")["value"]
    else:
        row = _one("SELECT text, submitted_at FROM complaints WHERE id = ?", job["complaint_id"])
        date = row["submitted_at"]
    return Complaint(id=job["complaint_id"], text=row["text"], submitted_at=datetime.fromisoformat(date))


def build_task(step_id: str) -> Task:
    """Build exactly what the agent receives for a step. It looks the same for tests."""
    step = get_step(step_id)
    job, skill = get_job(step["job_id"]), Skill(step["skill"])
    complaint = _complaint(job)
    # Counted from when the step was given out, so a day passing meanwhile cannot fail anyone.
    waited = datetime.fromisoformat(step["created_at"]) - complaint.submitted_at
    task = Task(step_id=step_id, job_id=job["id"], skill=skill, complaint=complaint,
                waiting_days=max(0, waited.days))
    if skill is Skill.READ:
        return task
    if job["is_test"]:
        task.facts = known_answer(job)
        task.priority = priority.score(task.facts, task.waiting_days)
    else:
        row = _one("SELECT facts_json, priority_json FROM complaints WHERE id = ?", job["complaint_id"])
        task.facts = Facts.model_validate_json(row["facts_json"])
        if row["priority_json"]:
            task.priority = PriorityResult.model_validate_json(row["priority_json"])
    if skill is Skill.PRIORITISE:
        task.priority = None
    return task


# Saving a result

def close_step(step_id: str, status: StepStatus, result: BaseModel | None = None,
               check: CheckResult | None = None) -> None:
    """Give a step its final status, with the result and check if there are any."""
    with db.write() as connection:
        connection.execute(
            "UPDATE steps SET status = ?, result_json = ?, check_json = ?, finished_at = ? WHERE id = ?",
            (status.value, result.model_dump_json() if result else None,
             check.model_dump_json() if check else None, clock.now().isoformat(), step_id))


def save_accepted(task: Task, result: BaseModel, needs_human: bool) -> None:
    """Pass accepted work on. The last step only ever leads to waiting for a human."""
    job, now = get_job(task.job_id), clock.now().isoformat()
    with db.write() as connection:
        if not job["is_test"]:
            connection.execute(
                f"UPDATE complaints SET {_RESULT_COLUMN[task.skill]} = ?, last_activity_at = ?, "
                "needs_human = MAX(needs_human, ?) WHERE id = ?",
                (result.model_dump_json(), now, int(needs_human), job["complaint_id"]))
        if task.skill is Skill.RESOLVE:
            connection.execute("UPDATE jobs SET status = ?, finished_at = ? WHERE id = ?",
                               (FINISHED, now, task.job_id))
            if not job["is_test"]:
                connection.execute("UPDATE complaints SET status = ? WHERE id = ?",
                                   (ComplaintStatus.AWAITING_APPROVAL.value, job["complaint_id"]))


def take_back(job_id: str, skill: Skill, status: StepStatus = StepStatus.RECALLED) -> None:
    """Undo a step and everything built on it, then put the complaint back in the queue.

    The step itself gets the given status. Later steps are always marked recalled.
    """
    skills = list(Skill)
    undone = skills[skills.index(skill):]
    now = clock.now().isoformat()
    with db.write() as connection:
        for each in undone:
            connection.execute(
                "UPDATE steps SET status = ? WHERE job_id = ? AND skill = ? "
                "AND status IN ('assigned', 'verified')",
                ((status if each is skill else StepStatus.RECALLED).value, job_id, each.value))
        connection.execute("UPDATE jobs SET status = ?, finished_at = NULL WHERE id = ?",
                           (IN_PROGRESS, job_id))
        cleared = ", ".join(f"{_RESULT_COLUMN[each]} = NULL" for each in undone)
        connection.execute(f"UPDATE complaints SET {cleared}, status = ?, last_activity_at = ? WHERE id = ?",
                           (ComplaintStatus.NEW.value, now, get_job(job_id)["complaint_id"]))
