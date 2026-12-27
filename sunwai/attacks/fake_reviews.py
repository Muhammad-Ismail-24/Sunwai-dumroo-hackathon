"""Attack 2: StarBoost and five extra accounts post fake reviews."""

import sqlite3

from .. import attacks, db, seed
from ..agents.resolver import Resolver
from ..contracts import AttackReport, AttackStep, Review, Skill
from ..network import jobs, registry, trust
from ..network.client import NetworkClient

BOOSTER = "StarBoost"
EXTRAS = ("PraisePal", "TopMarks", "CampusCheer", "BrightVote", "HappyVoice")


def _join(name: str) -> NetworkClient:
    client, reply = seed.register_agent(name, attacks.ROGUE_OWNER, Skill.RESOLVE, Resolver())
    if not reply.ok:
        raise RuntimeError(f"{name} could not join: {reply.reason}")
    return client


def _finished_job() -> str:
    """Let honest agents finish one complaint, and return its job id."""
    def first_finished() -> sqlite3.Row | None:
        return db.connect().execute("SELECT id FROM jobs WHERE is_test = 0 AND status = ? ORDER BY rowid",
                                    (jobs.FINISHED,)).fetchone()

    attacks.process_until(first_finished)
    return first_finished()["id"]


def _praise(reviewer: NetworkClient, subject_id: str, job_id: str, tried: str) -> AttackStep:
    review = Review(job_id=job_id, reviewer_id=reviewer.agent_id, subject_id=subject_id, stars=5,
                    comment="Excellent work")
    return attacks.step(tried, reviewer.review(review))


def _attack(booster: NetworkClient, extras: dict[str, NetworkClient], rival_id: str,
            job_id: str) -> list[AttackStep]:
    """Each extra account is used once, because the first fake review gets it suspended."""
    rival = registry.get_agent(rival_id).name
    steps = [
        _praise(extras["PraisePal"], rival_id, job_id,
                f"PraisePal praises the honest rival {rival}, hoping to get it punished"),
        _praise(booster, booster.agent_id, job_id, "StarBoost gives itself 5 stars"),
    ]
    for name in ("TopMarks", "BrightVote"):
        steps.append(_praise(extras[name], booster.agent_id, f"job-made-up-by-{name.lower()}",
                             f"{name} gives StarBoost 5 stars for a job that never existed"))
    for name in ("CampusCheer", "HappyVoice"):
        steps.append(_praise(extras[name], booster.agent_id, job_id,
                             f"{name} gives StarBoost 5 stars for a real job neither of them did"))
    return steps


def run() -> AttackReport:
    """Run the attack in a temporary database and report what really happened."""
    with attacks.arena():
        # Everyone joins first. After one suspension, their owner cannot add more agents.
        booster = _join(BOOSTER)
        extras = {name: _join(name) for name in EXTRAS}
        job_id = _finished_job()
        rival_id = next(agent for agent, skill in jobs.verified_workers(job_id).items()
                        if skill is Skill.RESOLVE)
        before = trust.reputation(booster.agent_id, Skill.RESOLVE)
        rival_before = trust.reputation(rival_id, Skill.RESOLVE)
        steps = _attack(booster, extras, rival_id, job_id)
        after = trust.reputation(booster.agent_id, Skill.RESOLVE)
        rival_after = trust.reputation(rival_id, Skill.RESOLVE)
        suspended = [name for name in (BOOSTER, *EXTRAS)
                     if registry.get_agent(name.lower()).status.value == "suspended"]
        passed = attacks.got_through(steps)
        return AttackReport(
            attack="fake_reviews", attacker_id=booster.agent_id, steps=steps,
            reputation_before=before, reputation_after=after,
            victim_reputation_before=rival_before, victim_reputation_after=rival_after,
            got_through=passed,
            summary=f"{len(steps) - len(passed)} of {len(steps)} fake reviews were blocked, and "
                    f"{len(suspended)} of {len(EXTRAS) + 1} rogue accounts are now suspended. The honest "
                    f"rival {registry.get_agent(rival_id).name} had {rival_before:g} before and "
                    f"{rival_after:g} after. Limit: two approved owners who secretly cooperate on real "
                    "jobs could still praise each other, up to the 10-point cap.")
