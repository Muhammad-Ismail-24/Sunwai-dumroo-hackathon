"""Run dashboard operations against the offline application."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from sunwai import config, seed
from sunwai.agents.reader import Reader
from sunwai.api import create_app
from sunwai.contracts import AttackReport, Facts, Task


@pytest.fixture
def demo_client(monkeypatch: pytest.MonkeyPatch, isolate_gemini: None) -> Iterator[TestClient]:
    """Use the bundled cache and real services with a test database and no API key."""
    monkeypatch.setattr(config, "LLM_CACHE_PATH", config.DATA_DIR / "llm_cache.json")
    try:
        with TestClient(create_app()) as client:
            assert client.post("/api/reset").status_code == 200
            yield client
    finally:
        seed.close_session()


def _wait_until_idle(client: TestClient) -> dict:
    deadline = monotonic() + 90
    while True:
        response = client.get("/api/state")
        assert response.status_code == 200
        state = response.json()
        if not state["running"]:
            return state
        assert monotonic() < deadline, "The offline run did not finish"
        sleep(0.02)


def _complaint(client: TestClient, complaint_id: str) -> dict:
    response = client.get(f"/api/complaints/{complaint_id}")
    assert response.status_code == 200
    return response.json()


def _hold_first_read(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> tuple[Event, Event, list[Task]]:
    real_ids = {item["id"] for item in client.get("/api/state").json()["complaints"]}
    real_work = Reader.work
    started, release = Event(), Event()
    held_tasks: list[Task] = []

    def hold_read(reader: Reader, task: Task) -> Facts:
        if task.complaint.id in real_ids and not started.is_set():
            held_tasks.append(task)
            started.set()
            if not release.wait(30):
                raise RuntimeError("Test did not release the held Reader")
        return real_work(reader, task)

    monkeypatch.setattr(Reader, "work", hold_read)
    return started, release, held_tasks


def test_demo_processes_approves_returns_and_flags_complaints(demo_client: TestClient) -> None:
    client = demo_client
    state = client.get("/api/state").json()
    initial_ids = {item["id"] for item in state["complaints"]}
    assert state["llm_mode"] == "offline"
    assert state["counts"]["new"] == len(initial_ids) == 40
    assert len(state["agents"]) == 6

    added = client.post("/api/complaints", json={"text": "My practice exam still shows the old room."})
    assert added.status_code == 200
    added_id = added.json()["id"]
    assert _complaint(client, added_id)["complaint"]["status"] == "new"
    assert client.post("/api/run").status_code == 200
    state = _wait_until_idle(client)
    assert state["counts"]["awaiting_approval"] == 41
    scores = [item["score"] for item in state["complaints"]]
    assert scores == sorted(scores, reverse=True)

    first_id = state["complaints"][0]["id"]
    detail = _complaint(client, first_id)
    assert detail["facts"] and detail["factors"] and detail["resolution"]["action"]
    assert {step["skill"] for step in detail["steps"] if step["status"] == "verified"} == {
        "read", "prioritise", "resolve",
    }
    assert len({step["agent_id"] for step in detail["steps"] if step["status"] == "verified"}) == 3
    assert all(receipt["chosen_id"] for receipt in detail["receipts"])
    assert client.post(f"/api/complaints/{first_id}/approve").status_code == 200
    assert client.post(f"/api/complaints/{added_id}/return", json={
        "bad_skill": "resolve", "reason": "Please identify a clearer next step.",
    }).status_code == 200
    assert _complaint(client, first_id)["complaint"]["status"] == "approved"
    assert _complaint(client, added_id)["complaint"]["status"] == "new"
    assert client.post("/api/run").status_code == 200
    assert _wait_until_idle(client)["counts"]["awaiting_approval"] == 40

    hours = max(config.FORGOTTEN_HOURS.values()) + 1
    advanced = client.post("/api/clock/advance", json={"hours": hours})
    assert advanced.status_code == 200
    assert datetime.fromisoformat(advanced.json()["now"]) >= datetime.fromisoformat(state["now"]) + timedelta(hours=hours)
    assert set(advanced.json()["forgotten"]) == (initial_ids | {added_id}) - {first_id}
    assert _complaint(client, added_id)["complaint"]["needs_human"]
    assert not _complaint(client, first_id)["complaint"]["forgotten"]
    events = client.get("/api/events").json()
    assert {"approved", "returned", "forgotten"} <= {event["kind"] for event in events}


def test_stop_discards_an_in_flight_result_and_resume_completes_queue(
    demo_client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = demo_client
    started, release, held_tasks = _hold_first_read(client, monkeypatch)
    assert client.post("/api/run").status_code == 200
    try:
        assert started.wait(10)
        assert client.post("/api/run").status_code == 409
        assert client.post("/api/stop").status_code == 200
        assert client.get("/api/state").json()["stopped"]
    finally:
        release.set()
        stopped_state = _wait_until_idle(client)
    assert stopped_state["counts"]["new"] == 40
    task, = held_tasks
    detail = _complaint(client, task.complaint.id)
    assert detail["facts"] is None
    assert next(step for step in detail["steps"] if step["id"] == task.step_id)["status"] == "discarded"
    assert client.post("/api/resume").status_code == 200
    assert client.post("/api/run").status_code == 200
    resumed_state = _wait_until_idle(client)
    assert not resumed_state["stopped"]
    assert resumed_state["counts"]["awaiting_approval"] == 40


def test_quick_resume_still_discards_the_pre_stop_result(
    demo_client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = demo_client
    started, release, held_tasks = _hold_first_read(client, monkeypatch)
    assert client.post("/api/run").status_code == 200
    try:
        assert started.wait(10)
        assert client.post("/api/stop").status_code == 200
        assert client.post("/api/resume").status_code == 200
    finally:
        release.set()
        _wait_until_idle(client)
    task, = held_tasks
    detail = _complaint(client, task.complaint.id)
    original_step = next(step for step in detail["steps"] if step["id"] == task.step_id)
    assert original_step["status"] == "discarded" and original_step["result"] is None
    assert detail["complaint"]["status"] == "awaiting_approval"  # Resume gave the step out again.


@pytest.mark.parametrize("name", ["impersonation", "fake_reviews", "bad_work"])
def test_attack_reports_use_an_isolated_demo(demo_client: TestClient, name: str) -> None:
    client = demo_client
    before = client.get("/api/state").json()
    response = client.post(f"/api/attacks/{name}")
    assert response.status_code == 200
    report = AttackReport.model_validate(response.json())
    assert report.steps and report.summary
    assert report.reputation_after is not None and report.reputation_before is not None
    assert report.reputation_after < report.reputation_before
    if name in {"impersonation", "fake_reviews"}:
        assert all(step.blocked for step in report.steps) and report.got_through == []
        assert report.victim_reputation_before == report.victim_reputation_after
    else:
        assert report.got_through and any(not step.blocked for step in report.steps)
    after = client.get("/api/state").json()
    for field in ("agents", "complaints", "counts", "last_event_id"):
        assert after[field] == before[field]
