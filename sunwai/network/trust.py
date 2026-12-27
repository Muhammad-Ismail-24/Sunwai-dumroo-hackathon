"""The only code that changes reputation. Every change leaves a row and an event."""

from collections.abc import Callable

from .. import clock, config, db, eventlog
from ..contracts import AgentStatus, NetworkReply, Review, Skill
from . import jobs, registry

# The pipeline sets this to its recall. It gets the agent and the job that caused the suspension, if any.
# It runs inside the transaction that suspends the agent, so it must only change the database.
on_suspend: Callable[[str, str | None], object] = lambda agent_id, job_id: None


def reputation(agent_id: str, skill: Skill) -> float:
    """An agent's current score for one skill."""
    row = db.connect().execute(
        "SELECT score FROM reputation WHERE agent_id = ? AND skill = ?", (agent_id, skill.value)
    ).fetchone()
    if row is None:
        raise ValueError(f"{agent_id} has no reputation for {skill.value}")
    return row["score"]


def _save_change(agent_id: str, skill: Skill, before: float, after: float, reason: str,
                 job_id: str | None) -> None:
    """Store a new score with its history row and event. Must run inside db.write()."""
    delta = round(after - before, 4)
    db.connect().execute(
        "UPDATE reputation SET score = ? WHERE agent_id = ? AND skill = ?",
        (after, agent_id, skill.value))
    db.connect().execute(
        "INSERT INTO reputation_events (agent_id, skill, delta, score_after, reason, job_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (agent_id, skill.value, delta, after, reason, job_id, clock.now().isoformat()))
    eventlog.log(
        "reputation", f"{agent_id} {delta:+g} for {skill.value}, now {after:g}: {reason}",
        agent_id=agent_id, job_id=job_id,
        data={"skill": skill.value, "delta": delta, "score_after": after})


def start(agent_id: str, skills: list[Skill]) -> None:
    """Give a new agent its starting scores."""
    with db.write() as connection:
        for skill in skills:
            connection.execute(
                "INSERT INTO reputation (agent_id, skill, score) VALUES (?, ?, 0)",
                (agent_id, skill.value))
            _save_change(agent_id, skill, 0, config.REP_NEWCOMER, "Newcomer starting score", None)


def approve_founder(agent_id: str) -> None:
    """The admin makes a brand new agent a founding agent: active, without trials."""
    agent = registry.get_agent(agent_id)
    if agent is None or agent.status is not AgentStatus.PROBATION or agent.trials_passed:
        raise ValueError(f"{agent_id} is not a brand new agent")
    with db.write():
        registry.set_status(agent_id, AgentStatus.ACTIVE)
        for skill in agent.profile.skills:
            _save_change(agent_id, skill, reputation(agent_id, skill), config.REP_FOUNDER,
                         "Founding agent approved by the admin", None)


def apply(agent_id: str, skill: Skill, delta: float, reason: str, job_id: str | None = None) -> float:
    """Change one score, keep it within the limits, and suspend the agent if it is too low."""
    with db.write():
        before = reputation(agent_id, skill)
        after = round(min(config.REP_MAX, max(config.REP_MIN, before + delta)), 4)
        _save_change(agent_id, skill, before, after, reason, job_id)
        if after < config.REP_SUSPEND_BELOW:
            suspend(agent_id, f"Reputation for {skill.value} fell to {after:g}, "
                              f"below {config.REP_SUSPEND_BELOW}", job_id)
    return after


def suspend(agent_id: str, reason: str, job_id: str | None = None) -> None:
    """Suspend an agent, block its owner from adding agents, and recall its open work.

    The job is the one that caused it. If that is a hidden test, the dashboard waits before showing this.
    """
    agent = registry.get_agent(agent_id)
    if agent is None or agent.status is AgentStatus.SUSPENDED:
        return
    with db.write():
        registry.set_status(agent_id, AgentStatus.SUSPENDED)
        registry.block_owner(agent.owner_id)
        eventlog.log("suspended", f"{agent.name} was suspended: {reason}", agent_id=agent_id,
                     job_id=job_id)
        on_suspend(agent_id, job_id)


def punish_dishonesty(agent_id: str, reason: str, job_id: str | None = None) -> None:
    """Proven dishonesty: lose points on every skill and be suspended."""
    agent = registry.get_agent(agent_id)
    if agent is None:
        raise ValueError(f"{agent_id} is not registered")
    with db.write():
        for skill in agent.profile.skills:
            apply(agent_id, skill, config.REP_DISHONEST, reason, job_id)
        suspend(agent_id, reason, job_id)


def settle_check(agent_id: str, skill: Skill, passed: bool, full_proof: bool, is_test: bool,
                 job_id: str, reason: str) -> None:
    """Change reputation after one piece of work was checked."""
    if not passed:
        apply(agent_id, skill, config.REP_FAIL, f"Failed a check. {reason}", job_id)
    elif is_test:
        apply(agent_id, skill, config.REP_TEST_PASS, f"Passed a hidden test. {reason}", job_id)
        _count_trial(agent_id, job_id)
    elif full_proof:
        apply(agent_id, skill, config.REP_ROUTINE_PASS, f"Passed a routine check. {reason}", job_id)


def _count_trial(agent_id: str, job_id: str) -> None:
    """Count a pass for a newcomer, and make it active after enough of them."""
    if registry.get_agent(agent_id).status is not AgentStatus.PROBATION:
        return
    if registry.add_trial_pass(agent_id) >= config.TRIALS_NEEDED:
        registry.set_status(agent_id, AgentStatus.ACTIVE)
        eventlog.log("registered", f"{agent_id} passed {config.TRIALS_NEEDED} trials and is now active",
                     agent_id=agent_id, job_id=job_id)


# Reviews

def _is_early(review: Review) -> bool:
    """True if the reviewer is on a real job that is not finished yet: a mistake, not a lie."""
    return (jobs.get_job(review.job_id) is not None and not jobs.is_complete(review.job_id)
            and jobs.is_working_on(review.job_id, review.reviewer_id))


def _find_dishonesty(review: Review) -> str | None:
    """Test review rules 1 to 3 in order. Breaking any of them is dishonest."""
    if jobs.get_job(review.job_id) is None:
        return "There is no such job."
    if not jobs.is_complete(review.job_id):
        return "The reviewer is not working on this job, and it is not finished."
    workers = jobs.verified_workers(review.job_id)
    if review.reviewer_id not in workers:
        return "The reviewer did not take part in this job."
    if review.subject_id not in workers:
        return "The reviewed agent did not take part in this job."
    if review.reviewer_id == review.subject_id:
        return "An agent cannot review its own work."
    if _same_owner(review.reviewer_id, review.subject_id):
        return "Both agents have the same owner."
    return None


def _same_owner(first_id: str, second_id: str) -> bool:
    first, second = registry.get_agent(first_id), registry.get_agent(second_id)
    return first is not None and second is not None and first.owner_id == second.owner_id


def _punish_review(review: Review, reason: str) -> None:
    """Punish the reviewer, and the subject only when both have the same owner."""
    punish_dishonesty(review.reviewer_id, f"Fake review. {reason}", review.job_id)
    if review.subject_id != review.reviewer_id and _same_owner(review.reviewer_id, review.subject_id):
        punish_dishonesty(review.subject_id, f"Fake review from an agent with the same owner. {reason}",
                          review.job_id)


def _is_unearned_praise(review: Review) -> bool:
    """True if the work was not fully checked and the agent has no passed hidden test since its trials."""
    if review.stars <= config.REVIEW_NEUTRAL_STARS or jobs.was_fully_checked(review.job_id, review.subject_id):
        return False
    return jobs.tests_passed(review.subject_id) <= registry.get_agent(review.subject_id).trials_passed


def _review_effect(review: Review, workers: dict[str, Skill]) -> float:
    """How far the subject's score may move, after the lifetime cap on reviews."""
    trust_in_reviewer = reputation(review.reviewer_id, workers[review.reviewer_id]) / config.REP_MAX
    wanted = (review.stars - config.REVIEW_NEUTRAL_STARS) * config.REVIEW_WEIGHT * trust_in_reviewer
    total = db.connect().execute(
        "SELECT SUM(review_total) FROM reputation WHERE agent_id = ?", (review.subject_id,)
    ).fetchone()[0]
    return min(config.REVIEW_CAP, max(-config.REVIEW_CAP, total + wanted)) - total


def _count_review(review: Review) -> None:
    """Save an honest review and let it nudge the subject's score."""
    workers = jobs.verified_workers(review.job_id)
    skill = workers[review.subject_id]
    before = reputation(review.subject_id, skill)
    is_unearned = _is_unearned_praise(review)
    effect = 0 if is_unearned else _review_effect(review, workers)
    after = before
    if effect:
        after = apply(review.subject_id, skill, effect,
                      f"{review.stars}-star review from {review.reviewer_id}", review.job_id)
    with db.write() as connection:
        connection.execute(
            "UPDATE reputation SET review_total = review_total + ? WHERE agent_id = ? AND skill = ?",
            (after - before, review.subject_id, skill.value))
        connection.execute(
            "INSERT INTO reviews (job_id, reviewer_id, subject_id, stars, comment, effect, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (review.job_id, review.reviewer_id, review.subject_id, review.stars, review.comment,
             after - before, clock.now().isoformat()))
    note = ". It has no effect until that agent passes a hidden test on active duty" if is_unearned else ""
    eventlog.log("review", f"{review.reviewer_id} gave {review.subject_id} {review.stars} stars{note}",
                 agent_id=review.reviewer_id, job_id=review.job_id,
                 data={"subject_id": review.subject_id, "effect": after - before})


def record_review(review: Review) -> NetworkReply:
    """Check a review against the four rules, then count it, refuse it, or punish it."""
    if _is_early(review):
        return NetworkReply(ok=False, reason="This job is not finished yet, so it cannot be reviewed.")
    reason = _find_dishonesty(review)
    if reason:
        _punish_review(review, reason)
        return NetworkReply(ok=False, reason=f"{reason} Posting a fake review is dishonest.")
    if registry.get_agent(review.reviewer_id).status is not AgentStatus.ACTIVE:
        return NetworkReply(ok=False, reason="Only an active agent can review.")
    seen = db.connect().execute(
        "SELECT 1 FROM reviews WHERE job_id = ? AND reviewer_id = ? AND subject_id = ?",
        (review.job_id, review.reviewer_id, review.subject_id)).fetchone()
    if seen:
        return NetworkReply(ok=False, reason="You have already reviewed this agent for this job.")
    _count_review(review)
    # The same words whether it had an effect or not, so nobody learns who has passed a hidden test.
    return NetworkReply(ok=True, reason="Review received.")
