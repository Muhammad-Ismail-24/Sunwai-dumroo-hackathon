"""Finding the right agent for a step, and explaining the choice."""

from uuid import uuid4

from .. import clock, config, db, eventlog
from ..contracts import Candidate, Excluded, Skill, TrustReceipt
from . import jobs, registry, trust


def _rank(agent: registry.Agent, skill: Skill, had_error: bool) -> Candidate:
    reputation, busy = trust.reputation(agent.id, skill), jobs.active_jobs(agent.id)
    note = ", but its earlier try at this step ended in an error" if had_error else ""
    return Candidate(
        agent_id=agent.id, name=agent.name, owner_id=agent.owner_id, reputation=reputation,
        active_jobs=busy, rank_score=reputation - config.LOAD_PENALTY * busy,
        reason=f"reputation {reputation:g}, holding {busy} other {'step' if busy == 1 else 'steps'}{note}")


def _is_fair_chance_turn(skill: Skill) -> bool:
    """True on every 4th search for this skill."""
    earlier = db.connect().execute(
        "SELECT COUNT(*) FROM receipts WHERE skill = ?", (skill.value,)).fetchone()[0]
    return (earlier + 1) % config.FAIR_CHANCE_EVERY == 0


def _save(receipt: TrustReceipt) -> None:
    with db.write() as connection:
        connection.execute(
            "INSERT INTO receipts (id, job_id, skill, receipt_json, created_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET receipt_json = excluded.receipt_json",
            (receipt.id, receipt.job_id, receipt.skill.value, receipt.model_dump_json(),
             clock.now().isoformat()))


def search(job_id: str, skill: Skill, requested_by: str) -> TrustReceipt:
    """Leave out agents that may not do this step, rank the rest, and save the receipt."""
    with db.write():
        candidates, after_error, excluded = [], [], []
        for agent in registry.all_agents():
            reason = jobs.why_not(agent, job_id, skill)
            if reason:
                excluded.append(Excluded(agent_id=agent.id, reason=f"{agent.name} {reason}"))
            elif jobs.had_error(job_id, skill, agent.id):
                after_error.append(_rank(agent, skill, had_error=True))
            else:
                candidates.append(_rank(agent, skill, had_error=False))
        candidates.sort(key=lambda candidate: (-candidate.rank_score, candidate.agent_id))
        if len(candidates) > 1 and _is_fair_chance_turn(skill):
            candidates.insert(0, candidates.pop().model_copy(update={"fair_chance": True}))
        candidates += after_error  # A retry tries the others first.
        receipt = TrustReceipt(id=f"receipt-{uuid4().hex[:12]}", job_id=job_id, skill=skill,
                               requested_by=requested_by, candidates=candidates, excluded=excluded)
        if not candidates:
            receipt.explanation = "No agent can take this step, so a human has to handle it."
        _save(receipt)
        eventlog.log(
            "search", f"{requested_by} looked for an agent to {skill.value}: "
                      f"{len(candidates)} can do it, {len(excluded)} left out",
            job_id=job_id, data={"receipt_id": receipt.id, "skill": skill.value})
    return receipt


def get_receipt(receipt_id: str) -> TrustReceipt | None:
    """Look up one trust receipt."""
    row = db.connect().execute(
        "SELECT receipt_json FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
    return TrustReceipt.model_validate_json(row["receipt_json"]) if row else None


def _explain(receipt: TrustReceipt, chosen: Candidate) -> str:
    """One sentence that a student would understand."""
    others = [candidate for candidate in receipt.candidates if candidate.agent_id != chosen.agent_id]
    if not others:
        return f"{chosen.name} was chosen because no other agent was allowed to take this step."
    if chosen.fair_chance:
        return (f"{chosen.name} was chosen because every {config.FAIR_CHANCE_EVERY}th search gives the "
                f"lowest-ranked agent a fair chance, ahead of {others[0].name}.")
    best = max(others, key=lambda candidate: candidate.rank_score)
    if chosen.rank_score > best.rank_score:
        return (f"{chosen.name} was chosen because it ranks highest ({chosen.reason}), "
                f"ahead of {best.name} ({best.reason}).")
    if chosen.rank_score == best.rank_score:
        return f"{chosen.name} was chosen from a tie with {best.name} ({chosen.reason})."
    return (f"{receipt.requested_by} chose {chosen.name} ({chosen.reason}) "
            f"although {best.name} ranks higher ({best.reason}).")


def record_choice(receipt_id: str, agent_id: str) -> TrustReceipt:
    """Write on the receipt who was chosen, and why."""
    receipt = get_receipt(receipt_id)
    chosen = next(c for c in receipt.candidates if c.agent_id == agent_id)
    receipt.chosen_id = agent_id
    receipt.explanation = _explain(receipt, chosen)
    _save(receipt)
    return receipt
