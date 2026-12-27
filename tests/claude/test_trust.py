"""The reputation table, suspension, blocked owners and reviews."""

import pytest

from trust_world import FEE_FACTS, FEE_TEXT, WIRE_FACTS
from sunwai import db
from sunwai.contracts import Review, Skill
from sunwai.network import jobs, registry, trust


@pytest.fixture
def team(world):
    return (world.agent("ReadFast"), world.agent("FairRank", Skill.PRIORITISE),
            world.agent("RouteRight", Skill.RESOLVE))


def set_rep(client, skill: Skill, score: float) -> None:
    trust.apply(client.agent_id, skill, score - trust.reputation(client.agent_id, skill), "Setup")


def review(reviewer, subject, job_id: str, stars: int = 5):
    return reviewer.review(Review(
        job_id=job_id, reviewer_id=reviewer.agent_id, subject_id=subject.agent_id, stars=stars))


def test_starting_scores(world) -> None:
    founder, newcomer = world.agent("Founder"), world.agent("Newbie", founder=False)
    assert (world.rep(founder), world.status(founder)) == (50, "active")
    assert (world.rep(newcomer), world.status(newcomer)) == (30, "probation")


def test_only_an_untested_newcomer_can_be_made_a_founder(world) -> None:
    founder = world.agent("Founder")
    trust.suspend(founder.agent_id, "Setup")
    with pytest.raises(ValueError):
        trust.approve_founder(founder.agent_id)


@pytest.mark.parametrize("is_test, full_proof, passed, change", [
    (True, True, True, 3), (False, True, True, 1), (False, False, True, 0),
    (True, True, False, -15), (False, True, False, -15), (False, False, False, -15)])
def test_check_rows_of_the_reputation_table(world, is_test, full_proof, passed, change) -> None:
    agent = world.agent("ReadFast")
    trust.settle_check(agent.agent_id, Skill.READ, passed, full_proof, is_test, "job", "Because")
    assert world.rep(agent) == 50 + change


def test_dishonesty_costs_40_on_every_skill_and_suspends(world) -> None:
    agent = world.agent("Both", second_skill=Skill.RESOLVE)
    set_rep(agent, Skill.READ, 90)
    trust.punish_dishonesty(agent.agent_id, "Lied")
    assert (world.rep(agent), world.rep(agent, Skill.RESOLVE)) == (50, 10)
    assert world.status(agent) == "suspended"


def test_scores_stay_between_0_and_100_and_history_adds_up(world) -> None:
    agent = world.agent("ReadFast")
    assert trust.apply(agent.agent_id, Skill.READ, 500, "Up") == 100
    assert trust.apply(agent.agent_id, Skill.READ, -500, "Down") == 0
    rows = db.connect().execute("SELECT * FROM reputation_events ORDER BY id").fetchall()
    assert [row["delta"] for row in rows] == [30, 20, 50, -100]
    assert [row["score_after"] for row in rows] == [30, 50, 100, 0]
    assert len(world.events("reputation")) == 4


def test_suspended_at_24_but_not_at_25(world) -> None:
    agent = world.agent("ReadFast")
    set_rep(agent, Skill.READ, 25)
    assert world.status(agent) == "active"
    set_rep(agent, Skill.READ, 24)
    assert world.status(agent) == "suspended"
    assert "suspended" in agent.search("j", Skill.PRIORITISE).reason


def test_suspension_blocks_the_owner_until_the_admin_clears_it(world) -> None:
    agent = world.agent("ReadFast", owner="council")
    trust.suspend(agent.agent_id, "Setup")
    assert "blocked" in world.try_register("Another", "council")[1].reason
    registry.clear_owner("council")
    assert world.try_register("Another", "council")[1].ok
    assert world.status(agent) == "suspended"


def test_suspension_calls_the_recall_hook_once(world, monkeypatch) -> None:
    recalled = []
    monkeypatch.setattr(trust, "on_suspend", lambda agent_id, job_id: recalled.append(agent_id))
    agent = world.agent("ReadFast")
    trust.punish_dishonesty(agent.agent_id, "Lied")
    trust.punish_dishonesty(agent.agent_id, "Lied again")
    assert recalled == [agent.agent_id]


def test_failing_the_first_trial_suspends_at_15(world) -> None:
    lazy = world.agent("LazyRead", founder=False)
    step_id = jobs.assign_step(world.job(truth=WIRE_FACTS), Skill.READ, lazy.agent_id)
    lazy.submit(step_id, WIRE_FACTS.model_copy(update={"life_or_safety_risk": False}))
    assert (world.rep(lazy), world.status(lazy)) == (15, "suspended")


def test_sleeper_is_suspended_at_24_on_its_first_failed_test(world) -> None:
    sleeper = world.agent("SpeedySolve", founder=False)
    lazy = WIRE_FACTS.model_copy(update={"life_or_safety_risk": False})
    for facts in (WIRE_FACTS, WIRE_FACTS, WIRE_FACTS, lazy):
        sleeper.submit(jobs.assign_step(
            world.job(truth=WIRE_FACTS), Skill.READ, sleeper.agent_id), facts)
    assert (world.rep(sleeper), world.status(sleeper)) == (24, "suspended")


# Reviews

def test_good_review_nudges_the_subject_only(world, team) -> None:
    job_id = world.finished_job(*team)
    before = world.rep(team[2], Skill.RESOLVE)
    assert review(team[0], team[2], job_id).ok
    assert world.rep(team[2], Skill.RESOLVE) == before + 0.5  # (5 - 3) * 0.5 * 50 / 100
    assert world.rep(team[0]) == 50


def test_condition_1_job_must_exist_and_be_finished(world, team) -> None:
    assert "no such job" in review(team[0], team[2], "made-up").reason
    assert world.status(team[0]) == "suspended"
    job_id = world.job()
    assert not review(team[1], team[2], job_id).ok
    assert world.rep(team[1], Skill.PRIORITISE) == 10


@pytest.mark.parametrize("submitted", [False, True])
def test_early_review_by_someone_on_the_job_is_refused_without_penalty(world, team, submitted) -> None:
    replies = []
    for truth in (None, WIRE_FACTS):  # A hidden test must get exactly the same answer.
        job_id = world.job(truth=truth)
        step_id = jobs.assign_step(job_id, Skill.READ, team[0].agent_id)
        if submitted:
            team[0].submit(step_id, WIRE_FACTS)
        before = world.rep(team[0])
        replies += [review(team[0], team[2], job_id), review(team[0], team[0], job_id)]
        assert world.rep(team[0]) == before and world.status(team[0]) == "active"
    assert all(reply == replies[0] for reply in replies)
    assert not replies[0].ok and "not finished yet" in replies[0].reason
    assert world.rep(team[2], Skill.RESOLVE) == 50


def test_early_review_does_not_use_up_the_real_one(world, team) -> None:
    job_id = world.job()
    jobs.assign_step(job_id, Skill.READ, team[0].agent_id)
    assert not review(team[0], team[2], job_id).ok
    with db.write() as connection:
        connection.execute("UPDATE steps SET status = 'error'")
    finish(world, job_id, team)
    assert review(team[0], team[2], job_id).ok


def test_early_review_by_an_outsider_is_still_dishonest(world, team) -> None:
    job_id = world.job()
    jobs.assign_step(job_id, Skill.READ, team[0].agent_id)
    assert not review(team[1], team[0], job_id).ok
    assert world.status(team[1]) == "suspended"
    assert world.rep(team[0]) == 50 and world.status(team[0]) == "active"


def test_condition_2_reviewer_must_have_worked_on_the_job(world, team) -> None:
    job_id = world.finished_job(*team)
    outsider = world.agent("StarOne")
    before = world.rep(team[2], Skill.RESOLVE)
    assert "did not take part" in review(outsider, team[2], job_id).reason
    assert (world.rep(outsider), world.status(outsider)) == (10, "suspended")
    # The rival gained nothing and lost nothing.
    assert world.rep(team[2], Skill.RESOLVE) == before and world.status(team[2]) == "active"


def test_condition_2_subject_must_have_worked_on_the_job(world, team) -> None:
    job_id = world.finished_job(*team)
    bystander = world.agent("Bystander")
    assert not review(team[0], bystander, job_id).ok
    assert world.status(team[0]) == "suspended" and world.rep(bystander) == 50


def test_condition_3_same_owner_punishes_both(world, team) -> None:
    job_id = world.finished_job(*team)
    booster = world.agent("StarOne", owner="quickfix")
    star = world.agent("StarBoost", owner="quickfix")
    assert not review(booster, star, job_id).ok
    assert world.status(booster) == world.status(star) == "suspended"
    assert world.rep(star) == 10


def test_self_review_is_punished_once(world, team) -> None:
    job_id = world.finished_job(*team)
    assert "own" in review(team[0], team[0], job_id).reason
    assert world.rep(team[0]) == 10


def test_condition_4_repeat_or_inactive_reviewer_is_refused_without_penalty(world, team) -> None:
    job_id = world.finished_job(*team)
    assert review(team[0], team[2], job_id).ok
    after = world.rep(team[2], Skill.RESOLVE)
    assert "already reviewed" in review(team[0], team[2], job_id, stars=1).reason
    registry.set_status(team[1].agent_id, registry.AgentStatus.PROBATION)
    assert "active" in review(team[1], team[2], job_id).reason
    assert world.rep(team[0]) == 50 and world.status(team[0]) == "active"
    assert world.rep(team[1], Skill.PRIORITISE) == 51
    assert world.rep(team[2], Skill.RESOLVE) == after


def test_reader_whose_step_was_rejected_cannot_review(world, team) -> None:
    failed = world.agent("ClearRead")
    job_id = world.job()
    bad = WIRE_FACTS.model_copy(update={"evidence": "invented words"})
    failed.submit(jobs.assign_step(job_id, Skill.READ, failed.agent_id), bad)
    finish(world, job_id, team)
    before = world.rep(team[2], Skill.RESOLVE)
    assert not review(failed, team[2], job_id, stars=1).ok
    assert world.rep(team[2], Skill.RESOLVE) == before
    # A retried step must not make honest partners look dishonest.
    assert review(team[0], team[2], job_id).ok


def finish(world, job_id: str, team) -> None:
    from sunwai import priority
    from sunwai.contracts import Resolution

    reader, prioritiser, resolver = team
    reader.submit(jobs.assign_step(job_id, Skill.READ, reader.agent_id), WIRE_FACTS)
    task = jobs.build_task(jobs.assign_step(job_id, Skill.PRIORITISE, prioritiser.agent_id))
    prioritiser.submit(task.step_id, priority.score(task.facts, task.waiting_days))
    step_id = jobs.assign_step(job_id, Skill.RESOLVE, resolver.agent_id)
    resolver.submit(step_id, Resolution(department="Maintenance", action="Repair"))


@pytest.mark.parametrize("stars, limit", [(5, 10), (1, -10)])
def test_lifetime_review_total_is_capped(world, team, stars, limit) -> None:
    reader, _, resolver = team
    set_rep(reader, Skill.READ, 100)
    total = 0.0
    for _ in range(12):  # Each review is worth 1 point, so 12 would pass the cap.
        job_id = world.finished_job(*team)
        before = world.rep(resolver, Skill.RESOLVE)
        assert review(reader, resolver, job_id, stars).ok
        total += world.rep(resolver, Skill.RESOLVE) - before
    assert total == limit


def test_review_cap_is_shared_by_all_skills_of_an_agent(world, team) -> None:
    agent = world.agent("Both", second_skill=Skill.RESOLVE)
    with db.write() as connection:
        connection.execute("UPDATE reputation SET review_total = 10 WHERE agent_id = 'both' AND skill = 'read'")
    job_id = world.finished_job(team[0], team[1], agent)
    before = world.rep(agent, Skill.RESOLVE)
    assert review(team[0], agent, job_id).ok
    assert world.rep(agent, Skill.RESOLVE) == before


def test_reviewer_id_must_be_the_sender(world, team) -> None:
    job_id = world.finished_job(*team)
    fake = Review(job_id=job_id, reviewer_id="fairrank", subject_id="routeright", stars=5)
    assert not team[0].review(fake).ok
    assert world.rep(team[1], Skill.PRIORITISE) == 51 and world.status(team[1]) == "active"


def test_reviewing_a_finished_hidden_test_looks_ordinary(world, team) -> None:
    real = world.finished_job(*team)
    hidden = world.finished_job(*team, truth=WIRE_FACTS)
    assert review(team[0], team[2], real) == review(team[0], team[2], hidden)


# Praise must be earned

def pass_a_test(world, reader) -> None:
    job_id = world.job(FEE_TEXT, truth=FEE_FACTS)
    assert reader.submit(jobs.assign_step(job_id, Skill.READ, reader.agent_id), FEE_FACTS).ok
    jobs.close_tests()


def test_praise_for_a_reader_waits_for_a_hidden_test_even_for_a_founder(world, team) -> None:
    before = world.rep(team[0])
    assert review(team[1], team[0], world.finished_job(*team)).ok
    assert world.rep(team[0]) == before
    assert "no effect" in world.events("review")[-1]["reason"]
    pass_a_test(world, team[0])
    before = world.rep(team[0])
    assert review(team[1], team[0], world.finished_job(*team)).ok
    assert world.rep(team[0]) > before


def test_trials_during_probation_do_not_earn_praise(world, team) -> None:
    sleeper = world.agent("Sleeper", founder=False)
    for _ in range(3):
        pass_a_test(world, sleeper)
    assert world.status(sleeper) == "active" and world.rep(sleeper) == 39
    review(team[1], sleeper, world.finished_job(sleeper, team[1], team[2]))
    assert world.rep(sleeper) == 39
    pass_a_test(world, sleeper)
    review(team[1], sleeper, world.finished_job(sleeper, team[1], team[2]))
    assert world.rep(sleeper) > 42


@pytest.mark.parametrize("stars", [1, 2])
def test_criticism_of_a_reader_always_counts(world, team, stars) -> None:
    before = world.rep(team[0])
    review(team[1], team[0], world.finished_job(*team), stars)
    assert world.rep(team[0]) < before


def test_praise_for_fully_checked_work_still_counts(world, team) -> None:
    job_id = world.finished_job(*team)
    before = world.rep(team[1], Skill.PRIORITISE), world.rep(team[2], Skill.RESOLVE)
    review(team[0], team[1], job_id)
    review(team[0], team[2], job_id)
    assert world.rep(team[1], Skill.PRIORITISE) > before[0] and world.rep(team[2], Skill.RESOLVE) > before[1]


def test_the_reply_does_not_say_whether_praise_counted(world, team) -> None:
    unearned = review(team[1], team[0], world.finished_job(*team))
    pass_a_test(world, team[0])
    assert review(team[1], team[0], world.finished_job(*team)) == unearned
