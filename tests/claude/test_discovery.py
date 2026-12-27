"""Who may be picked, in what order, and whether the receipt explains it."""

import json

import pytest

from trust_world import WIRE_FACTS
from sunwai import db
from sunwai.contracts import Permission, Skill
from sunwai.network import discovery, jobs, registry, trust


def search(job_id: str, skill: Skill = Skill.READ):
    return discovery.search(job_id, skill, requested_by="front-desk")


def reasons(receipt) -> dict[str, str]:
    return {item.agent_id: item.reason for item in receipt.excluded}


def test_each_exclusion_has_its_own_reason(world) -> None:
    lead = world.agent("ReadFast", owner="council")
    world.agent("HelpDesk", Skill.RESOLVE, owner="council")
    world.agent("NoRights", Skill.RESOLVE, permissions=[Permission.READ_COMPLAINT])
    for name in ("Paused", "Banned", "Failed", "Good"):
        world.agent(name, Skill.RESOLVE)
    world.agent("Newbie", Skill.RESOLVE, founder=False)
    registry.pause("paused")
    trust.suspend("banned", "Setup")
    job_id = world.job()
    lead.submit(jobs.assign_step(job_id, Skill.READ, lead.agent_id), WIRE_FACTS)
    with db.write() as connection:
        connection.execute(
            "INSERT INTO steps (id, job_id, skill, agent_id, status, created_at) "
            "VALUES ('old', ?, 'resolve', 'failed', 'rejected', '')", (job_id,))
    receipt = search(job_id, Skill.RESOLVE)
    why = reasons(receipt)
    assert [c.agent_id for c in receipt.candidates] == ["good"]
    assert "skill" in why["readfast"]
    assert "permission" in why["norights"]
    assert "paused" in why["paused"] and "suspended" in why["banned"]
    assert "probation" in why["newbie"]
    assert "already failed" in why["failed"]
    assert "same owner" in why["helpdesk"] and "ReadFast" in why["helpdesk"]


def test_agent_with_two_skills_cannot_hold_two_steps(world) -> None:
    both = world.agent("Both", second_skill=Skill.RESOLVE)
    job_id = world.job()
    jobs.assign_step(job_id, Skill.READ, both.agent_id)
    assert "both" in reasons(search(job_id, Skill.RESOLVE))


def test_ranking_uses_reputation_minus_load_and_ties_go_to_lower_id(world) -> None:
    for name in ("Charlie", "Alpha", "Bravo"):
        world.agent(name)
    trust.apply("charlie", Skill.READ, 4, "Setup")
    jobs.assign_step(world.job(), Skill.READ, "charlie")
    receipt = search(world.job())
    assert [(c.agent_id, c.rank_score) for c in receipt.candidates] == [
        ("alpha", 50), ("bravo", 50), ("charlie", 49)]
    assert receipt.candidates[2].active_jobs == 1


def test_every_fourth_search_per_skill_gives_a_fair_chance(world) -> None:
    for name in ("Alpha", "Bravo"):
        world.agent(name)
    world.agent("Solver", Skill.RESOLVE)
    trust.apply("alpha", Skill.READ, 20, "Setup")
    firsts = []
    for _ in range(8):
        search(world.job(), Skill.RESOLVE)  # Other skills must not move this counter.
        first = search(world.job()).candidates[0]
        firsts.append((first.agent_id, first.fair_chance))
    normal, fair = ("alpha", False), ("bravo", True)
    assert firsts == [normal, normal, normal, fair] * 2


def test_receipt_is_saved_and_explains_the_choice(world) -> None:
    world.agent("Alpha")
    world.agent("Bravo")
    receipt = search(world.job())
    discovery.record_choice(receipt.id, "bravo")
    row = db.connect().execute("SELECT * FROM receipts WHERE id = ?", (receipt.id,)).fetchone()
    saved = json.loads(row["receipt_json"])
    assert saved["chosen_id"] == "bravo"
    assert "Bravo" in saved["explanation"] and "Alpha" in saved["explanation"]
    assert saved["explanation"].count(". ") == 0  # One sentence.


@pytest.mark.parametrize("agents", [0, 1])
def test_nobody_eligible_is_explained(world, agents) -> None:
    if agents:
        world.agent("Newbie", founder=False)
    receipt = search(world.job())
    assert receipt.candidates == [] and "human" in receipt.explanation
