"""Every "must be true" line in docs/05_ATTACKS.md, checked on real runs."""

from contextlib import contextmanager
from functools import cache
from pathlib import Path

import pytest

from sunwai import attacks, cli, seed
from sunwai.attacks import bad_work, fake_reviews, impersonation
from sunwai.contracts import AttackReport, Skill, Task
from sunwai.datagen import generate
from sunwai.network import registry, verify

MODULES = {"impersonation": impersonation, "fake-reviews": fake_reviews, "bad-work": bad_work}


@cache
def run(name: str) -> tuple[AttackReport, dict[str, str]]:
    """Run an attack once and also note every agent's status at the end."""
    statuses: dict[str, str] = {}
    original = attacks.arena

    @contextmanager
    def arena():
        with original():
            yield
            statuses.update({agent.name: agent.status.value for agent in registry.all_agents()})

    attacks.arena = arena
    try:
        return MODULES[name].run(), statuses
    finally:
        attacks.arena = original


@pytest.mark.parametrize("name", MODULES)
def test_honest_agents_are_still_active(name) -> None:
    statuses = run(name)[1]
    assert {statuses[founder.name] for founder in seed.FOUNDERS} == {"active"}


@pytest.mark.parametrize("name", MODULES)
def test_the_live_database_is_untouched(name, fresh_db) -> None:
    from sunwai import db

    MODULES[name].run()
    assert db.connect().execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_attacks_never_write_to_the_database_or_the_trust_code() -> None:
    for path in Path(attacks.__file__).parent.glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for forbidden in ("db.write", "INSERT", "UPDATE", "DELETE", "trust.apply", "trust.punish",
                          "trust.suspend", "registry.set_status", "assign_step"):
            assert forbidden not in source, f"{path.name} uses {forbidden}"


def test_impersonation() -> None:
    report, statuses = run("impersonation")
    assert len(report.steps) == 4 and all(step.blocked for step in report.steps)
    replay, changed, look_alike, forged = [step.response for step in report.steps]
    assert "already used" in replay
    assert "does not match" in changed and "nobody is punished" in changed
    assert "too similar" in look_alike
    assert "ShadowDesk" in forged
    assert report.victim_reputation_before == report.victim_reputation_after
    assert statuses["ShadowDesk"] == "suspended" and statuses["RouteRight"] == "active"
    assert (report.reputation_before, report.reputation_after) == (30, 0)
    assert report.got_through == []


def test_fake_reviews() -> None:
    report, statuses = run("fake-reviews")
    assert all(step.blocked for step in report.steps) and report.got_through == []
    text = " ".join(step.response for step in report.steps)
    assert "no such job" in text and "did not take part" in text
    assert report.victim_reputation_before == report.victim_reputation_after
    assert report.reputation_after <= report.reputation_before
    assert statuses["StarBoost"] == "suspended"
    extras = {"PraisePal", "TopMarks", "CampusCheer", "BrightVote", "HappyVoice"}
    assert {statuses[name] for name in extras} == {"suspended"}


def test_bad_work_reports_what_really_happened() -> None:
    report, statuses = run("bad-work")
    assert statuses["QuickSkim"] == "suspended"
    assert any("QuickSkim" in step.tried and "15" in step.response and step.blocked for step in report.steps)
    caught = statuses["SpeedySolve"] == "suspended"
    assert ("was not caught" in report.summary) is not caught
    for number in ("handled", "wrong", "safety net", "repaired"):
        assert number in report.summary
    assert report.reputation_before == 39


@pytest.mark.parametrize("complaint", generate().hidden_tests, ids=lambda complaint: complaint.id[:8])
def test_a_lazy_answer_fails_every_hidden_test(complaint) -> None:
    task = Task(step_id="step", job_id="job", skill=Skill.READ, complaint=complaint)
    lazy = bad_work.LazyReader(honest_tasks=0).work(task)
    assert not verify.check_facts(complaint, lazy, generate().truth[complaint.id]).passed


def test_the_two_false_alarms_kept_their_wording_and_became_real_tests() -> None:
    data = generate()
    for claim in ("life is in danger", "top priority"):
        complaint = next(c for c in data.hidden_tests if claim in c.text)
        truth = data.truth[complaint.id]
        assert not truth.life_or_safety_risk and not truth.property_risk
        assert truth.deadline_hours < 48 and truth.people_affected >= 5
        assert str(truth.deadline_hours) in complaint.text and str(truth.people_affected) in complaint.text


@pytest.mark.parametrize("name", MODULES)
def test_attack_results_repeat(name) -> None:
    assert MODULES[name].run() == run(name)[0]


def test_attack_command_prints_the_real_report(capsys) -> None:
    assert cli.main(["attack", "impersonation"]) == 0
    output = capsys.readouterr().out
    report = run("impersonation")[0]
    for step in report.steps:
        assert step.tried in output and step.response in output
    assert report.summary in output
