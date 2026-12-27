"""The dashboard must not give away a hidden test while its job is still open."""

import json

import pytest

from sunwai import control, db, llm, pipeline, seed
from sunwai.agents.reader import Reader
from sunwai.attacks.bad_work import LazyReader
from sunwai.contracts import AgentStatus, Skill
from sunwai.network import jobs, registry


class NeverTest:
    def random(self) -> float:
        return 1.0

    def choice(self, items):
        return items[0]


@pytest.fixture(autouse=True)
def demo(fresh_db):
    seed.reset_demo()
    seed.session().random = NeverTest()


def events_after(event_id: int) -> list[dict]:
    return [dict(row) for row in db.connect().execute("SELECT * FROM events WHERE id > ?", (event_id,))]


def last_event() -> int:
    return db.connect().execute("SELECT MAX(id) FROM events").fetchone()[0]


def test_job() -> str:
    return db.connect().execute("SELECT id FROM jobs WHERE is_test = 1 ORDER BY rowid DESC").fetchone()[0]


test_job.__test__ = False


def assert_all_linked(start: int) -> list[str]:
    """Every event after this point carries the id of the latest hidden test."""
    found = events_after(start)
    for event in found:
        assert test_job() in (event["job_id"], json.loads(event["data_json"]).get("job_id")), event["reason"]
    return [event["kind"] for event in found]


def test_promotion_after_the_last_trial_is_linked() -> None:
    client, _ = seed.register_agent("NewReader", "quickfix", Skill.READ, Reader("fast"))
    for _ in range(2):
        pipeline._give_test(client.agent_id)
    start = last_event()
    pipeline._give_test(client.agent_id)
    assert registry.get_agent(client.agent_id).status is AgentStatus.ACTIVE
    assert "registered" in assert_all_linked(start)


def test_suspension_and_recall_caused_by_a_test_are_linked() -> None:
    control.pause_agent("readfast")
    waiting, approved = pipeline._waiting()[:2]
    pipeline.process(waiting)
    pipeline.process(approved)
    control.approve(approved)
    seed.session().workers["clearread"] = LazyReader(0)
    pipeline._give_test("clearread")
    start = last_event()
    while registry.get_agent("clearread").status is AgentStatus.ACTIVE:
        start = last_event()
        pipeline._give_test("clearread")
    kinds = assert_all_linked(start)
    assert "suspended" in kinds and kinds.count("recalled") == 2


@pytest.mark.parametrize("trouble", ["stop", "pause", "error"])
def test_a_test_that_goes_wrong_is_linked(trouble) -> None:
    class Trouble(Reader):
        def work(self, task):
            if trouble == "error":
                raise llm.LLMError("no answer")
            with db.write():
                jobs.set_stopped(True) if trouble == "stop" else registry.pause("clearread")
            return super().work(task)

    seed.session().workers["clearread"] = Trouble()
    start = last_event()
    pipeline._give_test("clearread")
    assert_all_linked(start)
