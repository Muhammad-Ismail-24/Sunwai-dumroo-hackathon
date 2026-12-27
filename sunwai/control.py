"""What a human can do: stop, resume, pause, approve and return."""

from . import config, db, eventlog, pipeline  # Importing pipeline connects suspensions to the recall.
from .contracts import AgentStatus, ComplaintStatus, Skill, StepStatus
from .network import jobs, registry, trust


def stop(reason: str) -> None:
    """Stop all agents. A result still on its way will be thrown away."""
    jobs.set_stopped(True)
    eventlog.log("stopped", f"All agents were stopped: {reason}")


def resume() -> None:
    """Let the agents work again."""
    jobs.set_stopped(False)
    eventlog.log("resumed", "A human let the agents work again")


def is_stopped() -> bool:
    """True while everything is stopped."""
    return jobs.is_stopped()


def _agent_with_status(agent_id: str, allowed: set[AgentStatus], action: str) -> registry.Agent:
    agent = registry.get_agent(agent_id)
    if agent is None:
        raise ValueError(f"There is no agent {agent_id}")
    if agent.status not in allowed:
        raise ValueError(f"{agent.name} is {agent.status.value}, so it cannot be {action}")
    return agent


def pause_agent(agent_id: str) -> None:
    """Stop one agent from acting."""
    agent = _agent_with_status(agent_id, {AgentStatus.ACTIVE, AgentStatus.PROBATION}, "paused")
    registry.pause(agent_id)
    eventlog.log("paused", f"A human paused {agent.name}", agent_id=agent_id)


def unpause_agent(agent_id: str) -> None:
    """Let a paused agent act again."""
    agent = _agent_with_status(agent_id, {AgentStatus.PAUSED}, "unpaused")
    registry.unpause(agent_id)
    eventlog.log("resumed", f"A human let {agent.name} work again", agent_id=agent_id)


def _job_with_a_human(complaint_id: str) -> tuple[str, bool]:
    """The latest job of a complaint a human is holding, and whether it was escalated."""
    row = db.connect().execute(
        "SELECT jobs.id, complaints.status FROM jobs JOIN complaints ON complaints.id = jobs.complaint_id "
        "WHERE complaints.id = ? AND complaints.status IN (?, ?) AND jobs.is_test = 0 "
        "ORDER BY jobs.rowid DESC LIMIT 1",
        (complaint_id, ComplaintStatus.AWAITING_APPROVAL.value, ComplaintStatus.ESCALATED.value)).fetchone()
    if row is None:
        raise ValueError("This complaint is not waiting for a human")
    return row["id"], row["status"] == ComplaintStatus.ESCALATED.value


def approve(complaint_id: str) -> None:
    """A human accepts the suggested action, or has handled an escalated complaint. Only this closes one."""
    with db.write() as connection:
        job_id, was_escalated = _job_with_a_human(complaint_id)
        connection.execute("UPDATE complaints SET status = 'approved', needs_human = 0 WHERE id = ?",
                           (complaint_id,))
        reason = ("A human handled this complaint personally and closed it" if was_escalated
                  else "A human approved the suggested action")
        eventlog.log("approved", reason, complaint_id=complaint_id, job_id=job_id)


def return_for_rework(complaint_id: str, bad_skill: Skill, reason: str) -> None:
    """Send work back. Only the agent who did the step the human names loses reputation.

    An escalated complaint has no finished work to blame, so it just starts again.
    """
    with db.write():
        job_id, was_escalated = _job_with_a_human(complaint_id)
        if was_escalated:
            _start_again(complaint_id, job_id, reason)
        else:
            _return_step(complaint_id, job_id, bad_skill, reason)


def _start_again(complaint_id: str, job_id: str, reason: str) -> None:
    """Queue an escalated complaint for a new job. Agents that failed on the old one may try again."""
    jobs.take_back(job_id, Skill.READ)
    jobs.close_job(job_id)
    with db.write() as connection:
        connection.execute("UPDATE complaints SET needs_human = 0 WHERE id = ?", (complaint_id,))
    eventlog.log("returned", f"A human asked for a new attempt from the start, and no agent is blamed: {reason}",
                 complaint_id=complaint_id, job_id=job_id)


def _return_step(complaint_id: str, job_id: str, bad_skill: Skill, reason: str) -> None:
    agent_id = next(agent for agent, skill in jobs.verified_workers(job_id).items() if skill is bad_skill)
    jobs.take_back(job_id, bad_skill, StepStatus.REJECTED)
    eventlog.log("returned", f"A human returned the {bad_skill.value} step by {agent_id}: {reason}",
                 agent_id=agent_id, complaint_id=complaint_id, job_id=job_id,
                 data={"skill": bad_skill.value})
    trust.apply(agent_id, bad_skill, config.REP_FAIL, f"A human returned its work: {reason}", job_id)
