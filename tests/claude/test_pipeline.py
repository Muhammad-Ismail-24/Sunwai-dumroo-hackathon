"""The whole flow: seeding, teamwork, retries, hidden tests, trials and recall."""

import json

import pytest

from sunwai import control, db, llm, pipeline, seed
from sunwai.agents.prioritiser import Prioritiser
from sunwai.agents.reader import Reader
from sunwai.agents.resolver import Resolver
from sunwai.contracts import Skill
from sunwai.datagen import HERO_COMPLAINT
from sunwai.network import jobs, registry, trust


class BadQuote(Reader):
    """Hands in a quote that is not in the complaint."""

    def work(self, task):
        return super().work(task).model_copy(update={"evidence": "words nobody wrote"})


class Broken(Reader):
    """Its language model never answers."""

    def work(self, task):
        raise llm.LLMError("no answer")


class FixedChance:
    """Stands in for the random generator: always or never give a hidden test."""

    def __init__(self, value: float) -> None:
        self.value = value

    def random(self) -> float:
        return self.value

    def choice(self, items):
        return items[0]


@pytest.fixture(autouse=True)
def demo(fresh_db):
    """Fresh demo data, with hidden tests switched off unless a test asks for them."""
    seed.reset_demo()
    seed.session().random = FixedChance(1.0)


def rows(query: str, *values) -> list[dict]:
    return [dict(row) for row in db.connect().execute(query, values)]


def ids(count: int) -> list[str]:
    return [row["id"] for row in rows("SELECT id FROM complaints ORDER BY submitted_at, id LIMIT ?", count)]


def complaint(complaint_id: str) -> dict:
    return rows("SELECT * FROM complaints WHERE id = ?", complaint_id)[0]


def steps(complaint_id: str) -> list[dict]:
    return rows("SELECT s.* FROM steps s JOIN jobs j ON j.id = s.job_id WHERE j.complaint_id = ? "
                "ORDER BY s.rowid", complaint_id)


def reader_rep(agent_id: str) -> float:
    return trust.reputation(agent_id, Skill.READ)


# Seeding

def test_reset_loads_the_demo(fresh_db) -> None:
    seed.reset_demo()  # Twice in a row must work.
    assert [r["status"] for r in rows("SELECT status FROM complaints")] == ["new"] * 40
    hidden = {r["complaint_id"] for r in rows("SELECT complaint_id FROM hidden_tests")}
    assert len(hidden) == 12 and not hidden & {r["id"] for r in rows("SELECT id FROM complaints")}
    agents = registry.all_agents()
    assert {a.name for a in agents} == {
        "ReadFast", "ClearRead", "FairRank", "QuickRank", "RouteRight", "HelpDesk"}
    assert all(a.status.value == "active" for a in agents)
    assert {r["score"] for r in rows("SELECT score FROM reputation")} == {50}
    owners = {a.name: a.owner_id for a in agents}
    assert owners["ReadFast"] == owners["HelpDesk"] and len(set(owners.values())) == 5
    assert rows("SELECT approved, blocked FROM owners WHERE id = 'quickfix'") == [
        {"approved": 1, "blocked": 0}]


def test_private_keys_are_not_in_the_database(fresh_db) -> None:
    keys = json.loads(fresh_db.with_suffix(".keys.json").read_text(encoding="utf-8"))
    stored = "\n".join(db.connect().iterdump())
    assert len(keys["agents"]) == 6
    assert not any(key in stored for group in keys.values() for key in group.values())


def test_agents_still_work_after_a_restart(monkeypatch) -> None:
    monkeypatch.setattr(seed, "_sessions", {})
    pipeline.process(ids(1)[0])
    assert complaint(ids(1)[0])["status"] == "awaiting_approval"


def test_main_complaint_is_six_days_old_whenever_the_demo_runs() -> None:
    hero = rows("SELECT id FROM complaints WHERE text = ?", HERO_COMPLAINT)[0]["id"]
    pipeline.process(hero)
    factors = json.loads(complaint(hero)["priority_json"])["factors"]
    assert "Waiting for 6 full days" in [factor["reason"] for factor in factors]


def test_add_complaint() -> None:
    new_id = seed.add_complaint("  The tap in the made-up lab drips.  ")
    assert complaint(new_id)["text"] == "The tap in the made-up lab drips."
    assert complaint(new_id)["status"] == "new"
    with pytest.raises(ValueError):
        seed.add_complaint("   ")


# Teamwork

def test_full_flow_ends_with_a_human() -> None:
    first = ids(1)[0]
    pipeline.process(first)
    row = complaint(first)
    assert row["status"] == "awaiting_approval"
    assert row["facts_json"] and row["priority_json"] and row["resolution_json"]
    assert [(s["skill"], s["status"]) for s in steps(first)] == [
        ("read", "verified"), ("prioritise", "verified"), ("resolve", "verified")]
    assert len(rows("SELECT * FROM reviews")) == 6


def test_the_reader_searches_for_and_chooses_its_partners() -> None:
    class PicksLast(Reader):
        def choose_partner(self, candidates):
            return candidates[-1].agent_id

    seed.session().workers["clearread"] = PicksLast("careful")
    first = ids(1)[0]
    pipeline.process(first)
    receipts = [json.loads(r["receipt_json"]) for r in rows("SELECT receipt_json FROM receipts ORDER BY rowid")]
    assert [r["requested_by"] for r in receipts] == ["front desk", "ClearRead", "ClearRead"]
    assert [r["chosen_id"] for r in receipts[1:]] == ["quickrank", "routeright"]
    assert [s["agent_id"] for s in steps(first)] == [r["chosen_id"] for r in receipts]


def test_receipt_shows_the_partner_left_out_for_sharing_an_owner() -> None:
    control.pause_agent("clearread")
    pipeline.process(ids(1)[0])
    receipt = json.loads(rows("SELECT receipt_json FROM receipts WHERE skill = 'resolve'")[0]["receipt_json"])
    reason = next(e["reason"] for e in receipt["excluded"] if e["agent_id"] == "helpdesk")
    assert "same owner as ReadFast" in reason and receipt["chosen_id"] == "routeright"


def test_failed_step_goes_to_another_agent() -> None:
    seed.session().workers["clearread"] = BadQuote("careful")
    first = ids(1)[0]
    pipeline.process(first)
    assert [(s["agent_id"], s["status"]) for s in steps(first)][:2] == [
        ("clearread", "rejected"), ("readfast", "verified")]
    assert reader_rep("clearread") == 35 and complaint(first)["status"] == "awaiting_approval"


def test_nobody_left_means_a_human_gets_it() -> None:
    seed.session().workers.update(clearread=BadQuote(), readfast=BadQuote())
    first = ids(1)[0]
    pipeline.process(first)
    assert complaint(first)["status"] == "escalated" and complaint(first)["needs_human"] == 1
    pipeline.process(first)  # Not waiting any more, so nothing happens.
    assert len(steps(first)) == 2


def test_llm_error_costs_nothing_and_another_agent_helps() -> None:
    seed.session().workers["clearread"] = Broken()
    first = ids(1)[0]
    pipeline.process(first)
    assert [(s["agent_id"], s["status"]) for s in steps(first)][:2] == [
        ("clearread", "error"), ("readfast", "verified")]
    assert reader_rep("clearread") == 50
    assert rows("SELECT * FROM events WHERE kind = 'llm_error'")


def test_llm_errors_everywhere_go_to_a_human_after_three_tries() -> None:
    seed.session().workers.update(clearread=Broken(), readfast=Broken())
    first = ids(1)[0]
    pipeline.process(first)
    assert [s["status"] for s in steps(first)] == ["error"] * 3
    assert complaint(first)["status"] == "escalated"
    assert reader_rep("clearread") == reader_rep("readfast") == 50


def test_result_of_the_wrong_shape_does_not_get_stuck() -> None:
    class WrongShape(Reader):
        def work(self, task):
            return Resolver().resolve("x", super().work(task).category)

    seed.session().workers["clearread"] = WrongShape()
    first = ids(1)[0]
    pipeline.process(first)
    assert steps(first)[0]["status"] == "error" and complaint(first)["status"] == "awaiting_approval"


# Stopping

def test_stop_during_a_step_discards_its_result_and_resume_finishes_it() -> None:
    class StoppedMidway(Reader):
        def work(self, task):
            control.stop("A person pressed stop")
            return super().work(task)

    honest = seed.session().workers["clearread"]
    seed.session().workers["clearread"] = StoppedMidway("careful")
    first = ids(1)[0]
    pipeline.process_all()
    assert [s["status"] for s in steps(first)] == ["discarded"]
    assert complaint(first)["status"] == "new" and complaint(first)["facts_json"] is None
    assert len(rows("SELECT * FROM steps")) == 1  # Nothing else was started.
    pipeline.process(first)
    assert len(rows("SELECT * FROM steps")) == 1
    seed.session().workers["clearread"] = honest
    control.resume()
    pipeline.process(first)
    assert complaint(first)["status"] == "awaiting_approval" and reader_rep("clearread") >= 50


def test_quick_resume_does_not_save_work_from_before_the_stop() -> None:
    class StoppedAndResumedMidway(Reader):
        times = 0

        def work(self, task):
            if self.times < 4:  # More often than the retries allowed: a stop is never a failed try.
                self.times += 1
                control.stop("A person pressed stop")
                control.resume()
            return super().work(task)

    for name in ("clearread", "readfast"):
        seed.session().workers[name] = StoppedAndResumedMidway("careful")
    seed.session().random.random = lambda: 1.0
    first = ids(1)[0]
    pipeline.process(first)
    statuses = [s["status"] for s in steps(first)]
    assert statuses[:4] == ["discarded"] * 4 and statuses[-3:] == ["verified"] * 3
    assert complaint(first)["status"] == "awaiting_approval" and reader_rep("clearread") >= 50


# Hidden tests and trials

def test_hidden_test_comes_first_and_stays_out_of_the_queue() -> None:
    seed.session().random = FixedChance(0.0)
    pipeline.process(ids(1)[0])
    tests = rows("SELECT * FROM jobs WHERE is_test = 1")
    assert len(tests) == 1
    assert tests[0]["status"] == "in_progress"  # Closing it now would show that it was a test.
    assert rows("SELECT COUNT(*) AS n FROM complaints")[0]["n"] == 40
    assert rows("SELECT delta FROM reputation_events WHERE job_id = ?", tests[0]["id"]) == [{"delta": 3}]


def test_no_agent_gets_the_same_hidden_test_twice() -> None:
    seed.session().random = FixedChance(0.0)
    control.pause_agent("readfast")
    for complaint_id in ids(14):
        pipeline.process(complaint_id)
    given = [r["complaint_id"] for r in rows("SELECT complaint_id FROM jobs WHERE is_test = 1")]
    assert len(given) == len(set(given)) == 12


def test_newcomer_is_tried_before_it_sees_a_real_complaint() -> None:
    client, reply = seed.register_agent("NewReader", "quickfix", Skill.READ, Reader("fast"))
    assert reply.ok
    pipeline.run_trials(client.agent_id)
    assert registry.get_agent(client.agent_id).status.value == "active" and reader_rep("newreader") == 39
    kinds = rows("SELECT is_test FROM jobs JOIN steps ON steps.job_id = jobs.id WHERE agent_id = 'newreader'")
    assert kinds == [{"is_test": 1}] * 3


@pytest.mark.parametrize("skill, worker", [(Skill.PRIORITISE, Prioritiser()), (Skill.RESOLVE, Resolver())])
def test_other_newcomers_are_tried_too(skill, worker) -> None:
    client, _ = seed.register_agent("NewHelper", "quickfix", skill, worker)
    pipeline.run_trials(client.agent_id)
    assert registry.get_agent(client.agent_id).status.value == "active"


def test_process_all_tries_newcomers_out_first() -> None:
    client, _ = seed.register_agent("NewReader", "quickfix", Skill.READ, Reader("fast"))
    pipeline.process_all()
    assert registry.get_agent(client.agent_id).status.value == "active"


# Recall

def test_paused_lead_hands_over_without_losing_points() -> None:
    class PausesTheLead(Prioritiser):
        def work(self, task):
            control.pause_agent("clearread")
            return super().work(task)

    seed.session().workers["fairrank"] = PausesTheLead()
    first = ids(1)[0]
    pipeline.process(first)
    before = reader_rep("clearread")
    assert complaint(first)["status"] == "new" and complaint(first)["facts_json"] is None
    seed.session().workers["fairrank"] = Prioritiser()
    pipeline.process(first)
    assert complaint(first)["status"] == "awaiting_approval" and reader_rep("clearread") == before


def test_rework_does_not_repeat_reviews() -> None:
    first = ids(1)[0]
    pipeline.process(first)
    control.return_for_rework(first, Skill.RESOLVE, "Wrong action")
    pipeline.process(first)
    assert len(rows("SELECT * FROM reviews")) == 10  # Six, plus four with the new resolver.
    assert rows("SELECT * FROM events WHERE kind = 'rejected_message'") == []


def test_recall_sends_open_work_back_and_others_repair_it() -> None:
    first, second = ids(2)
    control.pause_agent("readfast")
    pipeline.process(first)
    pipeline.process(second)
    control.approve(second)
    control.unpause_agent("readfast")
    trust.suspend("clearread", "Setup")
    row = complaint(first)
    assert row["status"] == "new"
    assert row["facts_json"] is row["priority_json"] is row["resolution_json"] is None
    assert {s["status"] for s in steps(first)} == {"recalled"}
    approved = complaint(second)
    assert approved["status"] == "approved" and approved["needs_human"] == 1 and approved["facts_json"]
    assert pipeline.recall("clearread") == []  # Nothing is left to send back.
    pipeline.process(first)
    assert complaint(first)["status"] == "awaiting_approval"
    assert [s["agent_id"] for s in steps(first) if s["status"] == "verified"][0] == "readfast"


def test_recall_keeps_the_work_that_did_not_depend_on_the_bad_agent() -> None:
    first = ids(1)[0]
    pipeline.process(first)
    resolver = steps(first)[2]["agent_id"]
    trust.suspend(resolver, "Setup")
    assert complaint(first)["facts_json"] and complaint(first)["resolution_json"] is None
    assert [s["status"] for s in steps(first)] == ["verified", "verified", "recalled"]
    pipeline.process(first)
    assert len(steps(first)) == 4 and steps(first)[3]["agent_id"] != resolver
    assert complaint(first)["status"] == "awaiting_approval"


def test_recall_while_the_same_complaint_is_being_processed() -> None:
    class SuspendsTheLead(Prioritiser):
        def work(self, task):
            trust.suspend("clearread", "Caught while this job was running")
            return super().work(task)

    seed.session().workers["fairrank"] = SuspendsTheLead()
    first = ids(1)[0]
    pipeline.process(first)
    assert complaint(first)["status"] == "new"  # The run let go of it instead of carrying on.
    pipeline.process(first)
    assert complaint(first)["status"] == "awaiting_approval"
    assert trust.reputation("fairrank", Skill.PRIORITISE) >= 50


def test_everything_is_processed_and_two_runs_match() -> None:
    results = []
    for _ in range(2):
        seed.reset_demo()
        pipeline.process_all()
        assert {r["status"] for r in rows("SELECT status FROM complaints")} == {"awaiting_approval"}
        assert rows("SELECT * FROM jobs WHERE status = 'in_progress'") == []
        results.append((
            rows("SELECT id, facts_json, priority_json, resolution_json FROM complaints ORDER BY id"),
            rows("SELECT agent_id, score FROM reputation ORDER BY agent_id"),
            rows("SELECT agent_id, skill, status FROM steps ORDER BY rowid")))
    assert results[0] == results[1]
