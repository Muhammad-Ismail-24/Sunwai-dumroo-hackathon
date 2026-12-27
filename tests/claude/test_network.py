"""Permissions, job flow, the stop button, and keeping hidden tests hidden."""

import json

import pytest

from trust_world import ALL_PERMISSIONS, FEE_FACTS, FEE_TEXT, WIRE_FACTS, WIRE_TEXT
from sunwai import clock, db, priority
from sunwai.contracts import Permission, Resolution, Skill
from sunwai.network import jobs, registry, trust


@pytest.fixture
def team(world):
    return (world.agent("ReadFast"), world.agent("FairRank", Skill.PRIORITISE),
            world.agent("RouteRight", Skill.RESOLVE))


def complaint_row(job_id: str):
    return db.connect().execute(
        "SELECT * FROM complaints WHERE id = ?", (jobs.get_job(job_id)["complaint_id"],)).fetchone()


def test_three_agents_finish_a_complaint_using_only_the_client(world, team) -> None:
    job_id = world.finished_job(*team)
    row = complaint_row(job_id)
    assert row["status"] == "awaiting_approval"  # Only a human can go further.
    assert row["needs_human"] == 1
    assert json.loads(row["priority_json"])["score"] == 60
    assert json.loads(row["resolution_json"])["department"] == "Maintenance"
    assert jobs.get_job(job_id)["status"] == "finished"
    assert jobs.get_job(job_id)["lead_agent_id"] == "readfast"
    assert [world.rep(team[0]), world.rep(team[1], Skill.PRIORITISE),
            world.rep(team[2], Skill.RESOLVE)] == [50, 51, 51]


def test_no_message_can_close_a_complaint(world, team) -> None:
    job_id = world.finished_job(*team)
    step = db.connect().execute("SELECT id FROM steps WHERE skill = 'resolve'").fetchone()["id"]
    for result in ({"department": "Maintenance", "action": "Close", "status": "approved"},
                   {"status": "approved"}):
        message = team[2].envelope("submit", {"step_id": step, "result": result})
        assert not world.network.handle(message).ok
    assert complaint_row(job_id)["status"] == "awaiting_approval"


@pytest.mark.parametrize("skill, missing", [
    (Skill.READ, Permission.WRITE_FACTS), (Skill.PRIORITISE, Permission.WRITE_SCORE),
    (Skill.RESOLVE, Permission.PROPOSE_ACTION), (Skill.READ, Permission.READ_COMPLAINT)])
def test_agent_without_the_permission_cannot_be_given_the_step(world, skill, missing) -> None:
    allowed = [p for p in ALL_PERMISSIONS[skill] if p is not missing]
    agent = world.agent("Limited", skill, permissions=allowed)
    with pytest.raises(jobs.NotAllowed, match="permission"):
        jobs.assign_step(world.job(), skill, agent.agent_id)


def test_submit_rechecks_the_permission(world) -> None:
    reader = world.agent("ReadFast")
    step_id = jobs.assign_step(world.job(), Skill.READ, reader.agent_id)
    profile = registry.get_agent(reader.agent_id).profile
    weaker = profile.model_copy(update={"permissions": [Permission.READ_COMPLAINT]})
    with db.write() as connection:
        connection.execute("UPDATE agents SET profile_json = ?", (weaker.model_dump_json(),))
    assert "permission" in reader.submit(step_id, WIRE_FACTS).reason
    assert world.step_status(step_id) == "assigned"


def test_search_needs_permission_and_the_lead_role(world, team) -> None:
    reader, prioritiser, _ = team
    job_id = world.job()
    jobs.assign_step(job_id, Skill.READ, reader.agent_id)
    assert "permission" in prioritiser.search(job_id, Skill.RESOLVE).reason
    outsider = world.agent("ClearRead")
    assert "leading" in outsider.search(job_id, Skill.PRIORITISE).reason
    assert not reader.search(job_id, Skill.READ).ok  # The front desk picks readers.
    assert not reader.search("no-such-job", Skill.PRIORITISE).ok


def test_only_the_holder_can_submit_a_step(world, team) -> None:
    step_id = jobs.assign_step(world.job(), Skill.READ, team[0].agent_id)
    thief = world.agent("ClearRead")
    taken, unknown = thief.submit(step_id, WIRE_FACTS), thief.submit("nope", WIRE_FACTS)
    assert not taken.ok and taken == unknown  # The reply does not confirm that a step exists.
    assert world.step_status(step_id) == "assigned"


def test_second_submit_changes_nothing(world) -> None:
    reader = world.agent("ReadFast")
    step_id = jobs.assign_step(world.job(truth=WIRE_FACTS), Skill.READ, reader.agent_id)
    assert reader.submit(step_id, WIRE_FACTS).ok
    assert world.rep(reader) == 53
    bad = WIRE_FACTS.model_copy(update={"life_or_safety_risk": False})
    for result in (WIRE_FACTS, bad):
        assert "already" in reader.submit(step_id, result).reason
    assert world.rep(reader) == 53


def test_rejected_reader_loses_the_job(world, team) -> None:
    reader = team[0]
    job_id = world.job()
    step_id = jobs.assign_step(job_id, Skill.READ, reader.agent_id)
    reader.submit(step_id, WIRE_FACTS.model_copy(update={"evidence": "invented words"}))
    assert world.step_status(step_id) == "rejected" and world.rep(reader) == 35
    assert complaint_row(job_id)["facts_json"] is None
    assert "leading" in reader.search(job_id, Skill.PRIORITISE).reason
    with pytest.raises(jobs.NotAllowed, match="already failed"):
        jobs.assign_step(job_id, Skill.READ, reader.agent_id)


def test_assign_needs_a_matching_unused_receipt(world, team) -> None:
    reader, prioritiser, _ = team
    first, second = world.job(), world.job()
    for job_id in (first, second):
        reader.submit(jobs.assign_step(job_id, Skill.READ, reader.agent_id), WIRE_FACTS)
    receipt = reader.search(first, Skill.PRIORITISE).data["receipt"]["id"]
    who = prioritiser.agent_id
    assert not reader.assign(first, Skill.PRIORITISE, who, "made-up").ok
    assert not reader.assign(second, Skill.PRIORITISE, who, receipt).ok
    assert not reader.assign(first, Skill.RESOLVE, who, receipt).ok
    assert not reader.assign(first, Skill.PRIORITISE, "routeright", receipt).ok
    assert reader.assign(first, Skill.PRIORITISE, who, receipt).ok
    assert not reader.assign(first, Skill.PRIORITISE, who, receipt).ok


def test_a_retry_needs_a_new_search(world, team) -> None:
    reader, prioritiser, _ = team
    world.agent("QuickRank", Skill.PRIORITISE)
    job_id = world.job()
    reader.submit(jobs.assign_step(job_id, Skill.READ, reader.agent_id), WIRE_FACTS)
    receipt = reader.search(job_id, Skill.PRIORITISE).data["receipt"]["id"]
    step_id = reader.assign(job_id, Skill.PRIORITISE, prioritiser.agent_id, receipt).data["step_id"]
    prioritiser.submit(step_id, priority.score(FEE_FACTS, 0))
    assert world.step_status(step_id) == "rejected"
    assert "already used" in reader.assign(job_id, Skill.PRIORITISE, "quickrank", receipt).reason
    receipt = reader.search(job_id, Skill.PRIORITISE).data["receipt"]["id"]
    assert reader.assign(job_id, Skill.PRIORITISE, "quickrank", receipt).ok


def test_assign_rechecks_the_agent_after_the_search(world, team) -> None:
    reader, prioritiser, _ = team
    job_id = world.job()
    reader.submit(jobs.assign_step(job_id, Skill.READ, reader.agent_id), WIRE_FACTS)
    receipt = reader.search(job_id, Skill.PRIORITISE).data["receipt"]["id"]
    registry.pause(prioritiser.agent_id)
    assert "paused" in reader.assign(job_id, Skill.PRIORITISE, prioritiser.agent_id, receipt).reason


def test_steps_must_happen_in_order(world, team) -> None:
    reader, _, resolver = team
    job_id = world.job()
    jobs.assign_step(job_id, Skill.READ, reader.agent_id)
    receipt = reader.search(job_id, Skill.RESOLVE).data["receipt"]["id"]
    assert "earlier step" in reader.assign(job_id, Skill.RESOLVE, resolver.agent_id, receipt).reason


def test_newcomer_can_never_be_given_a_real_complaint(world) -> None:
    newcomer = world.agent("NewReader", founder=False)
    with pytest.raises(jobs.NotAllowed, match="probation"):
        jobs.assign_step(world.job(), Skill.READ, newcomer.agent_id)
    assert jobs.assign_step(world.job(truth=WIRE_FACTS), Skill.READ, newcomer.agent_id)


def test_stop_button_discards_the_result(world, team) -> None:
    reader = team[0]
    job_id = world.job()
    step_id = jobs.assign_step(job_id, Skill.READ, reader.agent_id)
    jobs.set_stopped(True)
    bad = WIRE_FACTS.model_copy(update={"evidence": "invented words"})
    assert "discarded" in reader.submit(step_id, bad).reason
    assert world.step_status(step_id) == "discarded" and world.rep(reader) == 50
    assert jobs.get_step(step_id)["result_json"] is None
    assert complaint_row(job_id)["facts_json"] is None
    assert "stopped" in reader.search(job_id, Skill.PRIORITISE).reason
    jobs.set_stopped(False)
    assert "discarded" in reader.submit(step_id, WIRE_FACTS).reason


def test_malformed_result_is_refused_and_costs_nothing(world, team) -> None:
    step_id = jobs.assign_step(world.job(), Skill.READ, team[0].agent_id)
    assert not team[0].submit(step_id, Resolution(department="x", action="y")).ok
    assert world.step_status(step_id) == "assigned" and world.rep(team[0]) == 50


def test_safety_net_flags_a_person_without_a_penalty(world, team) -> None:
    job_id = world.job()
    lazy = WIRE_FACTS.model_copy(update={"life_or_safety_risk": False})
    team[0].submit(jobs.assign_step(job_id, Skill.READ, team[0].agent_id), lazy)
    assert complaint_row(job_id)["needs_human"] == 1 and world.rep(team[0]) == 50
    assert world.events("needs_human")


def replies_seen_by_reader(world, reader, truth, facts) -> str:
    """Everything the network tells a reader about one job, with random ids removed."""
    job_id = world.job(truth=truth)
    step_id = jobs.assign_step(job_id, Skill.READ, reader.agent_id)
    replies = [reader.submit(step_id, facts), reader.submit(step_id, facts),
               reader.search(job_id, Skill.PRIORITISE)]
    receipt_id = replies[-1].data.get("receipt", {}).get("id", "none")
    replies.append(reader.assign(job_id, Skill.PRIORITISE, "fairrank", receipt_id))
    step = replies[-1].data.get("step_id", "none")
    with db.write() as connection:  # Free the prioritiser so both runs see the same workload.
        connection.execute("UPDATE steps SET status = 'error' WHERE status = 'assigned'")
    trust.apply(reader.agent_id, Skill.READ, 50 - world.rep(reader), "Same start for both runs")
    text = json.dumps([reply.model_dump(mode="json") for reply in replies])
    for value, label in ((job_id, "JOB"), (step_id, "STEP"), (receipt_id, "RECEIPT"), (step, "NEXT")):
        text = text.replace(value, label)
    return text


@pytest.mark.parametrize("facts", [WIRE_FACTS, WIRE_FACTS.model_copy(update={"evidence": "invented"})])
def test_replies_are_identical_for_tests_and_real_complaints(world, team, facts) -> None:
    real = replies_seen_by_reader(world, team[0], None, facts)
    hidden = replies_seen_by_reader(world, team[0], WIRE_FACTS, facts)
    assert real == hidden
    assert not any(word in real.lower() for word in ("test", "trial", "truth", "probation", "hidden"))


def test_submit_reply_does_not_reveal_a_failed_hidden_test(world) -> None:
    """A real quote always passes on a real complaint, so 'failed' would expose the test."""
    reader = world.agent("LazyRead")
    lazy = WIRE_FACTS.model_copy(update={"life_or_safety_risk": False})
    real = reader.submit(jobs.assign_step(world.job(), Skill.READ, reader.agent_id), lazy)
    hidden = reader.submit(
        jobs.assign_step(world.job(truth=WIRE_FACTS), Skill.READ, reader.agent_id), lazy)
    assert real == hidden
    assert world.rep(reader) == 35


def test_trial_replies_and_tasks_look_ordinary(world) -> None:
    newcomer = world.agent("NewReader", founder=False)
    seen = []
    for _ in range(3):
        step_id = jobs.assign_step(world.job(truth=WIRE_FACTS), Skill.READ, newcomer.agent_id)
        seen.append(jobs.build_task(step_id).model_dump_json())
        seen.append(newcomer.submit(step_id, WIRE_FACTS).model_dump_json())
    assert world.status(newcomer) == "active" and world.rep(newcomer) == 39
    assert not any(word in "".join(seen).lower() for word in ("test", "trial", "truth", "probation"))


@pytest.mark.parametrize("skill", [Skill.PRIORITISE, Skill.RESOLVE])
def test_later_skills_are_tried_with_known_facts_filled_in(world, skill) -> None:
    newcomer = world.agent("Newcomer", skill, founder=False)
    job_id = world.job(FEE_TEXT, truth=FEE_FACTS, waiting_days=3)
    task = jobs.build_task(jobs.assign_step(job_id, skill, newcomer.agent_id))
    assert task.facts == FEE_FACTS and task.waiting_days == 3
    if skill is Skill.PRIORITISE:
        result = priority.score(task.facts, task.waiting_days)
    else:
        assert task.priority is not None
        result = Resolution(department="Accounts", action="Correct the receipt")
    newcomer.submit(task.step_id, result)
    assert world.rep(newcomer, skill) == 33


def test_hidden_test_keeps_its_date_when_used_twice(world) -> None:
    world.job(FEE_TEXT, truth=FEE_FACTS, waiting_days=2)
    reader = world.agent("ReadFast")
    other = world.agent("ClearRead")
    dates = [jobs.build_task(jobs.assign_step(jobs.open_job("C-001", is_test=True), Skill.READ,
                                              agent.agent_id)).complaint.submitted_at
             for agent in (reader, other)]
    assert dates[0] == dates[1]


def test_slow_prioritiser_is_not_punished_when_a_day_passes(world, team) -> None:
    reader, prioritiser, _ = team
    job_id = world.job(FEE_TEXT)
    reader.submit(jobs.assign_step(job_id, Skill.READ, reader.agent_id), FEE_FACTS)
    receipt = reader.search(job_id, Skill.PRIORITISE).data["receipt"]["id"]
    step_id = reader.assign(job_id, Skill.PRIORITISE, prioritiser.agent_id, receipt).data["step_id"]
    task = jobs.build_task(step_id)
    clock.advance(30)
    prioritiser.submit(step_id, priority.score(task.facts, task.waiting_days))
    assert world.step_status(step_id) == "verified"


def test_a_failure_while_saving_undoes_everything(world, team, monkeypatch) -> None:
    step_id = jobs.assign_step(world.job(), Skill.READ, team[0].agent_id)
    monkeypatch.setattr(trust, "settle_check", lambda *args: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        team[0].submit(step_id, WIRE_FACTS)
    assert world.step_status(step_id) == "assigned"


def test_wire_text_is_the_only_thing_an_agent_sees(world, team) -> None:
    task = jobs.build_task(jobs.assign_step(world.job(), Skill.READ, team[0].agent_id))
    assert task.complaint.text == WIRE_TEXT and task.facts is None and task.priority is None
