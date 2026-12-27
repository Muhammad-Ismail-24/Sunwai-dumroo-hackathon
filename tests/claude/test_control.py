"""What a human can do, and the forgotten-complaint alarm."""

import pytest

from sunwai import alarm, clock, control, db, pipeline, seed
from sunwai.agents.reader import Reader
from sunwai.contracts import Skill
from sunwai.network import jobs, registry, trust


class NeverTest:
    def random(self) -> float:
        return 1.0


@pytest.fixture
def complaint_id(fresh_db) -> str:
    """The first complaint of a fresh demo, without hidden tests."""
    seed.reset_demo()
    seed.session().random = NeverTest()
    return row("SELECT id FROM complaints ORDER BY submitted_at, id")["id"]


def row(query: str, *values) -> dict:
    return dict(db.connect().execute(query, values).fetchone())


def complaint(complaint_id: str) -> dict:
    return row("SELECT * FROM complaints WHERE id = ?", complaint_id)


def events(kind: str) -> list[dict]:
    return [dict(e) for e in db.connect().execute("SELECT * FROM events WHERE kind = ?", (kind,))]


def test_stop_and_resume(complaint_id) -> None:
    control.stop("Judge asked")
    assert control.is_stopped() and "Judge asked" in events("stopped")[0]["reason"]
    pipeline.process_all()
    assert complaint(complaint_id)["status"] == "new"
    control.resume()
    assert not control.is_stopped() and events("resumed")


def test_only_finished_work_can_be_approved(complaint_id) -> None:
    with pytest.raises(ValueError):
        control.approve(complaint_id)
    with pytest.raises(ValueError):
        control.approve("no-such-complaint")
    pipeline.process(complaint_id)
    control.approve(complaint_id)
    after = complaint(complaint_id)
    assert (after["status"], after["needs_human"]) == ("approved", 0)
    with pytest.raises(ValueError):
        control.return_for_rework(complaint_id, Skill.READ, "Too late")


@pytest.mark.parametrize("skill, kept", [(Skill.READ, 0), (Skill.PRIORITISE, 1), (Skill.RESOLVE, 2)])
def test_return_costs_only_the_agent_for_the_named_step(complaint_id, skill, kept) -> None:
    pipeline.process(complaint_id)
    workers = {s: a for a, s in jobs.verified_workers(row("SELECT id FROM jobs")["id"]).items()}
    before = {s: trust.reputation(a, s) for s, a in workers.items()}
    control.return_for_rework(complaint_id, skill, "This is wrong")
    after = {s: trust.reputation(a, s) for s, a in workers.items()}
    assert {s: after[s] - before[s] for s in after} == {s: -15 if s is skill else 0 for s in after}
    returned = row("SELECT status FROM steps WHERE skill = ?", skill.value)
    assert returned["status"] == "rejected"  # This is what keeps the same agent from getting it again.
    current = complaint(complaint_id)
    assert current["status"] == "new"
    columns = ("facts_json", "priority_json", "resolution_json")
    assert [current[c] is not None for c in columns] == [i < kept for i in range(3)]
    pipeline.process(complaint_id)
    again = {s: a for a, s in jobs.verified_workers(row("SELECT id FROM jobs")["id"]).items()}
    assert complaint(complaint_id)["status"] == "awaiting_approval" and again[skill] != workers[skill]


# Escalated complaints

def escalate(complaint_id: str) -> None:
    """Both readers hand in invented quotes, so nobody is left."""
    class BadQuote(Reader):
        def work(self, task):
            return super().work(task).model_copy(update={"evidence": "words nobody wrote"})

    honest = dict(seed.session().workers)
    seed.session().workers.update(clearread=BadQuote(), readfast=BadQuote())
    pipeline.process(complaint_id)
    seed.session().workers.update(honest)
    assert complaint(complaint_id)["status"] == "escalated"


def all_scores() -> list[tuple]:
    return [tuple(r) for r in db.connect().execute("SELECT agent_id, score FROM reputation ORDER BY agent_id")]


def test_approving_an_escalated_complaint_means_a_human_handled_it(complaint_id) -> None:
    escalate(complaint_id)
    before = all_scores()
    control.approve(complaint_id)
    after = complaint(complaint_id)
    assert (after["status"], after["needs_human"]) == ("approved", 0) and all_scores() == before
    assert "personally" in events("approved")[-1]["reason"]
    pipeline.process(complaint_id)
    assert complaint(complaint_id)["status"] == "approved"


def test_returning_an_escalated_complaint_tries_again_and_punishes_nobody(complaint_id) -> None:
    escalate(complaint_id)
    before = all_scores()
    control.return_for_rework(complaint_id, Skill.READ, "Try once more")
    after = complaint(complaint_id)
    assert (after["status"], after["needs_human"]) == ("new", 0) and all_scores() == before
    pipeline.process(complaint_id)  # Readers who failed before may try again.
    assert complaint(complaint_id)["status"] == "awaiting_approval"
    control.return_for_rework(complaint_id, Skill.READ, "Not good")  # The new attempt is the one returned.
    assert complaint(complaint_id)["status"] == "new"


def test_returned_escalation_drops_work_that_was_accepted_before(complaint_id) -> None:
    for agent_id in ("routeright", "helpdesk"):
        control.pause_agent(agent_id)
    pipeline.process(complaint_id)
    assert complaint(complaint_id)["status"] == "escalated" and complaint(complaint_id)["facts_json"]
    for agent_id in ("routeright", "helpdesk"):
        control.unpause_agent(agent_id)
    control.return_for_rework(complaint_id, Skill.RESOLVE, "There is a resolver now")
    assert complaint(complaint_id)["facts_json"] is None
    pipeline.process(complaint_id)
    assert complaint(complaint_id)["status"] == "awaiting_approval"


def test_an_agent_cannot_take_an_escalated_complaint_from_the_human(complaint_id) -> None:
    for agent_id in ("routeright", "helpdesk"):
        control.pause_agent(agent_id)
    pipeline.process(complaint_id)
    control.unpause_agent("routeright")
    job = row("SELECT * FROM jobs")
    reply = seed.session().client(job["lead_agent_id"]).search(job["id"], Skill.RESOLVE)
    assert not reply.ok and complaint(complaint_id)["status"] == "escalated"


def test_pause_and_unpause(complaint_id) -> None:
    control.pause_agent("clearread")
    assert registry.get_agent("clearread").status.value == "paused" and events("paused")
    pipeline.process(complaint_id)
    assert row("SELECT agent_id FROM steps WHERE skill = 'read'")["agent_id"] == "readfast"
    control.unpause_agent("clearread")
    assert registry.get_agent("clearread").status.value == "active"
    with pytest.raises(ValueError):
        control.pause_agent("nobody")


# The alarm

def keep_only(complaint_id: str) -> None:
    with db.write() as connection:
        connection.execute("DELETE FROM complaints WHERE id != ?", (complaint_id,))


def test_old_demo_complaints_are_not_flagged_at_once(complaint_id) -> None:
    assert alarm.check_forgotten() == []


def test_unscored_complaint_is_flagged_once_and_nobody_is_blamed(complaint_id) -> None:
    clock.advance(23)
    assert alarm.check_forgotten() == []
    clock.advance(2)
    assert len(alarm.check_forgotten()) == 40
    assert alarm.check_forgotten() == []
    assert complaint(complaint_id)["forgotten"] == complaint(complaint_id)["needs_human"] == 1
    assert {trust.reputation(a, Skill.READ) for a in ("clearread", "readfast")} == {50}


def test_agent_holding_the_step_loses_five_once(complaint_id) -> None:
    keep_only(complaint_id)
    jobs.assign_step(jobs.open_job(complaint_id), Skill.READ, "clearread")
    clock.advance(25)
    assert alarm.check_forgotten() == [complaint_id]
    assert alarm.check_forgotten() == []
    assert trust.reputation("clearread", Skill.READ) == 45
    assert "ClearRead" in events("forgotten")[0]["reason"]


def test_a_waiting_human_is_named_and_no_agent_is_blamed(complaint_id) -> None:
    keep_only(complaint_id)
    pipeline.process(complaint_id)
    before = [tuple(r) for r in db.connect().execute("SELECT * FROM reputation")]
    clock.advance(3.9)
    assert alarm.check_forgotten() == []
    clock.advance(0.2)  # The first complaint is urgent, so its limit is 4 hours.
    assert alarm.check_forgotten() == [complaint_id]
    assert "human" in events("forgotten")[0]["reason"] and events("forgotten")[0]["agent_id"] is None
    assert before == [tuple(r) for r in db.connect().execute("SELECT * FROM reputation")]


def test_approved_complaints_are_skipped(complaint_id) -> None:
    keep_only(complaint_id)
    pipeline.process(complaint_id)
    control.approve(complaint_id)
    clock.advance(1000)
    assert alarm.check_forgotten() == []
