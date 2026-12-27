"""Exercise the dashboard API with SQLite rows and fake operations."""

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from sunwai import clock, config, db, eventlog
from sunwai.api import create_app
from sunwai.commands import serve
from sunwai.contracts import AttackReport, Skill
from sunwai.services import Services


def _insert_complaint(
    complaint_id: str, score: int | None = None, status: str = "new",
) -> None:
    now = clock.now().isoformat()
    priority = None
    if score is not None:
        priority = json.dumps({
            "score": score,
            "level": "urgent" if score >= 50 else "low",
            "factors": [{"name": "safety", "points": score, "reason": "Fixture reason"}] if score else [],
        })
    with db.write() as connection:
        connection.execute(
            "INSERT INTO complaints (id, text, submitted_at, status, last_activity_at, facts_json, "
            "priority_json, resolution_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (complaint_id, "Fictional complaint", now, status, now,
             '{"category":"facilities"}' if score is not None else None, priority,
             '{"department":"Maintenance","action":"Inspect the room"}' if score else None),
        )


def _insert_agent() -> None:
    with db.write() as connection:
        connection.execute(
            "INSERT INTO owners (id, name, public_key) VALUES ('owner', 'Demo Owner', 'key')"
        )
        connection.execute(
            "INSERT INTO agents (id, name, owner_id, profile_json, status, created_at) "
            "VALUES ('reader', 'Demo Reader', 'owner', ?, 'active', ?)",
            (json.dumps({
                "skills": ["read"], "permissions": ["write_facts"],
                "description": "Reads complaints", "public_key": "key", "owner_signature": "signature",
            }), clock.now().isoformat()),
        )
        connection.execute("INSERT INTO reputation (agent_id, skill, score) VALUES ('reader', 'read', 50)")


def _insert_job(job_id: str, complaint_id: str, *, is_test: bool = False) -> None:
    with db.write() as connection:
        now = clock.now().isoformat()
        connection.execute(
            "INSERT INTO jobs (id, complaint_id, is_test, status, created_at) "
            "VALUES (?, ?, ?, 'in_progress', ?)", (job_id, complaint_id, is_test, now),
        )
        connection.execute(
            "INSERT INTO steps (id, job_id, skill, agent_id, result_json, created_at) "
            "VALUES (?, ?, 'read', 'reader', ?, ?)",
            (f"step-{job_id}", job_id, json.dumps({"summary": "Fixture"}), now),
        )
        connection.execute(
            "INSERT INTO receipts (id, job_id, skill, receipt_json, created_at) "
            "VALUES (?, ?, 'read', ?, ?)",
            (f"receipt-{job_id}", job_id, json.dumps({"id": f"receipt-{job_id}"}), now),
        )


def _report(name: str) -> AttackReport:
    return AttackReport(
        attack=name, attacker_id="fixture", steps=[], reputation_before=50,
        reputation_after=10, summary="Fixture report",
    )


@dataclass
class _FakeOperations:
    calls: list[tuple[object, ...]] = field(default_factory=list)
    stopped: bool = False

    def actions(self) -> Services:
        def add(text: str) -> str:
            self.calls.append(("add", text))
            _insert_complaint("added")
            return "added"

        def change_stop(value: bool, reason: str = "") -> None:
            self.stopped = value
            self.calls.append(("stop", reason) if value else ("resume",))

        def check_forgotten() -> list[str]:
            self.calls.append(("check_forgotten",))
            return ["older"]

        return Services(
            reset_demo=lambda: self.calls.append(("reset",)),
            add_complaint=add,
            process_all=lambda: self.calls.append(("process_all",)),
            stop=lambda reason: change_stop(True, reason),
            resume=lambda: change_stop(False),
            is_stopped=lambda: self.stopped,
            pause_agent=lambda agent: self.calls.append(("pause", agent)),
            unpause_agent=lambda agent: self.calls.append(("unpause", agent)),
            approve=lambda complaint: self.calls.append(("approve", complaint)),
            return_for_rework=lambda complaint, skill, reason: self.calls.append(
                ("return", complaint, skill, reason)
            ),
            check_forgotten=check_forgotten,
            impersonation=lambda: _report("impersonation"),
            fake_reviews=lambda: _report("fake_reviews"),
            bad_work=lambda: _report("bad_work"),
        )


@pytest.fixture
def api_client() -> Iterator[tuple[TestClient, Services, _FakeOperations]]:
    """Build a client using independent fake services."""
    fake = _FakeOperations()
    services = fake.actions()
    with TestClient(create_app(services)) as client:
        yield client, services, fake


def test_state_shape_score_sort_and_real_complaint_detail(api_client) -> None:
    client, _, _ = api_client
    _insert_agent()
    _insert_complaint("aaa-unscored")
    _insert_complaint("zero", 0)
    _insert_complaint("high", 70, "awaiting_approval")
    _insert_job("regular", "high")
    eventlog.log("assigned", "An agent was assigned", job_id="regular")

    state = client.get("/api/state").json()
    required = {"stopped", "running", "llm_mode", "now", "agents", "complaints", "counts", "last_event_id"}
    assert set(state) in (required, required | {"pace"})
    if "pace" in state:
        assert state["pace"] >= 0
    assert state["llm_mode"] == "offline" and state["now"].endswith("Z")
    assert state["stopped"] is state["running"] is False
    assert state["counts"] == {"new": 2, "in_progress": 0, "awaiting_approval": 1, "approved": 0, "escalated": 0}
    assert [(item["id"], item["score"]) for item in state["complaints"]] == [
        ("high", 70), ("zero", 0), ("aaa-unscored", None),
    ]
    assert state["complaints"][0] == {
        "id": "high", "text": "Fictional complaint", "category": "facilities",
        "status": "awaiting_approval", "score": 70, "level": "urgent", "waiting_days": 0,
        "forgotten": False, "needs_human": False, "department": "Maintenance",
    }
    assert state["agents"] == [{
        "id": "reader", "name": "Demo Reader", "owner": "Demo Owner", "status": "active",
        "skills": ["read"], "permissions": ["write_facts"], "description": "Reads complaints",
        "active_jobs": 1, "reputation": {"read": 50},
    }]
    assert state["last_event_id"] == 1
    detail = client.get("/api/complaints/high").json()
    assert detail["complaint"]["id"] == "high"
    assert detail["facts"] == {"category": "facilities"}
    assert detail["factors"][0]["reason"] == "Fixture reason"
    assert detail["resolution"]["department"] == "Maintenance"
    assert detail["steps"][0]["result"] == {"summary": "Fixture"}
    assert detail["receipts"] == [{"id": "receipt-regular"}]


def test_hidden_rows_wait_for_job_completion_and_polling_preserves_order(api_client) -> None:
    client, _, _ = api_client
    _insert_agent()
    _insert_complaint("regular")
    with db.write() as connection:
        connection.execute(
            "INSERT INTO hidden_tests VALUES ('hidden', 'A hidden scenario', ?)",
            (json.dumps({"secret": "truth"}),),
        )
    _insert_job("hidden-job", "hidden", is_test=True)
    _insert_job("other-test-job", "regular", is_test=True)
    eventlog.log("registered", "Public registration")
    eventlog.log("reputation", "Passed a hidden test", job_id="hidden-job")
    eventlog.log("submitted", "Linked by complaint", complaint_id="hidden")
    eventlog.log("assigned", "Linked by step", data={"step_id": "step-hidden-job"})
    eventlog.log("search", "Linked by receipt", data={"receipt_id": "receipt-hidden-job"})
    eventlog.log("resumed", "Public decision after the test")

    state = client.get("/api/state").json()
    assert state["counts"]["new"] == 1 and state["agents"][0]["active_jobs"] == 0
    assert state["last_event_id"] == 1
    assert [item["id"] for item in state["complaints"]] == ["regular"]
    assert [item["kind"] for item in client.get("/api/events").json()] == ["registered"]
    assert client.get("/api/events?after_id=1").json() == []
    assert client.get("/api/complaints/hidden").status_code == 404
    regular = client.get("/api/complaints/regular").json()
    assert regular["steps"] == regular["receipts"] == []

    with db.write() as connection:
        connection.execute("UPDATE jobs SET status = 'finished', finished_at = ?", (clock.now().isoformat(),))
    assert [item["id"] for item in client.get("/api/events?after_id=1").json()] == [2, 3, 4, 5, 6]
    assert client.get("/api/state").json()["last_event_id"] == 6
    assert client.get("/api/state").json()["counts"]["new"] == 1
    hidden = client.get("/api/complaints/hidden")
    assert hidden.status_code == 200 and "secret" not in hidden.text
    assert hidden.json()["steps"][0]["id"] == "step-hidden-job"
    assert hidden.json()["receipts"] == [{"id": "receipt-hidden-job"}]


@pytest.mark.parametrize(
    ("link", "previously_hidden"),
    [
        ({"job_id": "test-job"}, True),
        ({"complaint_id": "hidden"}, True),
        ({"step_id": "step-test-job"}, True),
        ({"receipt_id": "receipt-test-job"}, True),
        ({"job_id": "other", "complaint_id": "hidden"}, True),
        ({"job_id": "other"}, False),
    ],
)
def test_event_visibility_resolves_payload_only_links(api_client, link, previously_hidden) -> None:
    client, _, _ = api_client
    _insert_job("test-job", "hidden", is_test=True)
    eventlog.log("search", "A linked event", data=link)
    assert bool(client.get("/api/events").json()) == (not previously_hidden)


def test_post_callbacks_and_clock(api_client) -> None:
    client, _, fake = api_client
    _insert_agent()
    assert client.post("/api/complaints", json={"text": "  A fictional issue  "}).json() == {"id": "added"}
    assert fake.calls == [("add", "A fictional issue")]
    assert client.post("/api/stop").json() == {"ok": True}
    assert client.get("/api/state").json()["stopped"] is True
    assert client.post("/api/resume").status_code == 200
    assert client.get("/api/state").json()["stopped"] is False
    assert client.post("/api/agents/reader/pause").status_code == 200
    assert client.post("/api/agents/reader/unpause").status_code == 200
    assert client.post("/api/complaints/added/approve").status_code == 200
    assert client.post("/api/complaints/added/return", json={
        "bad_skill": "read", "reason": "Check the quote",
    }).status_code == 200
    before = clock.now()
    advanced = client.post("/api/clock/advance", json={"hours": 4}).json()
    assert advanced["forgotten"] == ["older"]
    assert (clock.now() - before).total_seconds() >= 14_400
    assert client.post("/api/reset").status_code == 200
    assert fake.calls[1][0] == "stop" and fake.calls[1][1]
    assert fake.calls[2:] == [
        ("resume",), ("pause", "reader"), ("unpause", "reader"), ("approve", "added"),
        ("return", "added", Skill.READ, "Check the quote"), ("check_forgotten",), ("reset",),
    ]


@pytest.mark.parametrize("name", ["impersonation", "fake_reviews", "bad_work"])
def test_attack_route_returns_report(api_client, name: str) -> None:
    client, _, _ = api_client
    response = client.post(f"/api/attacks/{name}")
    assert response.status_code == 200
    assert response.json() == _report(name).model_dump(mode="json")


@pytest.mark.parametrize(
    ("method", "path", "body", "status"),
    [
        ("GET", "/api/complaints/missing", None, 404),
        ("POST", "/api/complaints/missing/approve", None, 404),
        ("POST", "/api/complaints/missing/return", {"bad_skill": "read", "reason": "x"}, 404),
        ("POST", "/api/agents/missing/pause", None, 404),
        ("POST", "/api/agents/missing/unpause", None, 404),
        ("POST", "/api/attacks/unknown", None, 404),
        ("POST", "/api/complaints", {"text": " \n "}, 422),
        ("POST", "/api/complaints", {"text": "x" * 2001}, 422),
        ("POST", "/api/complaints", {"text": 7}, 422),
        ("POST", "/api/complaints/any/return", {"bad_skill": "unknown", "reason": "x"}, 422),
        ("GET", "/api/events?after_id=-1", None, 422),
        ("POST", "/api/clock/advance", {"hours": 1e100}, 422),
    ],
)
def test_error_shape(api_client, method, path, body, status) -> None:
    client, _, fake = api_client
    response = client.request(method, path, json=body)
    assert response.status_code == status
    assert set(response.json()) == {"detail"} and isinstance(response.json()["detail"], str)
    assert fake.calls == []


def _wait_until_idle(client: TestClient) -> None:
    deadline = monotonic() + 4
    while client.get("/api/state").json()["running"]:
        assert monotonic() < deadline
        sleep(0.01)


def test_run_returns_while_worker_is_busy_and_allows_stop(api_client) -> None:
    client, services, _ = api_client
    started, release = Event(), Event()

    def process() -> None:
        started.set()
        if release.wait(5):
            eventlog.log("verified", "Background work finished")

    services.process_all = process
    try:
        assert client.post("/api/run").json() == {"ok": True}
        assert started.wait(3)
        assert client.get("/api/state").json()["running"] is True
        assert client.post("/api/run").status_code == 409
        assert client.post("/api/reset").status_code == 409
        assert client.post("/api/stop").status_code == 200
        assert client.get("/api/state").json()["stopped"] is True
    finally:
        release.set()
        _wait_until_idle(client)
    assert client.get("/api/events").json()[0]["reason"] == "Background work finished"


def test_worker_failure_is_logged_and_next_run_can_start(api_client) -> None:
    client, services, fake = api_client
    original = services.process_all

    def crash() -> None:
        raise RuntimeError("test failure detail")

    services.process_all = crash
    assert client.post("/api/run").status_code == 200
    _wait_until_idle(client)
    event, = client.get("/api/events").json()
    assert event["kind"] == "llm_error"
    assert "RuntimeError" in event["reason"] and "test failure detail" not in event["reason"]
    services.process_all = original
    assert client.post("/api/run").status_code == 200
    _wait_until_idle(client)
    assert ("process_all",) in fake.calls


def test_dashboard_placeholder_and_static_assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    web_dir = tmp_path / "web"
    monkeypatch.setattr(config, "WEB_DIR", web_dir)
    with TestClient(create_app(_FakeOperations().actions())) as client:
        response = client.get("/")
        assert response.status_code == 200 and "coming soon" in response.text
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<h1>Dashboard</h1>", encoding="utf-8")
    (web_dir / "app.js").write_text("console.log('fixture');", encoding="utf-8")
    with TestClient(create_app(_FakeOperations().actions())) as client:
        assert client.get("/").text == "<h1>Dashboard</h1>"
        assert client.get("/app.js").status_code == 200
        assert client.get("/api/state").json()["complaints"] == []


def test_serve_seeds_empty_database_and_preserves_seeded_database(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeOperations()
    monkeypatch.setattr(serve, "real_services", fake.actions)
    addresses: list[tuple[str, int]] = []

    def run_server(app, *, host: str, port: int) -> None:
        assert app.title == "Sunwai"
        addresses.append((host, port))

    monkeypatch.setattr(serve.uvicorn, "run", run_server)
    from sunwai.cli import main

    assert main(["serve"]) == 0
    _insert_complaint("already-seeded")
    assert main(["serve"]) == 0
    assert fake.calls == [("reset",)]
    assert addresses == [("127.0.0.1", 8000), ("127.0.0.1", 8000)]


@pytest.mark.parametrize(("delta", "status", "shown"), [(3, "active", 50), (-15, "active", 50), (-40, "suspended", 10)])
def test_state_holds_back_points_from_a_pending_hidden_test(api_client, delta, status, shown) -> None:
    client, _, _ = api_client
    _insert_agent()
    _insert_job("test-job", "hidden", is_test=True)
    with db.write() as connection:
        connection.execute("UPDATE reputation SET score = 50 + ?", (delta,))
        connection.execute("UPDATE agents SET status = ?", (status,))
        connection.execute(
            "INSERT INTO reputation_events (agent_id, skill, delta, score_after, reason, job_id, created_at) "
            "VALUES ('reader', 'read', ?, ?, 'Hidden test', 'test-job', ?)",
            (delta, 50 + delta, clock.now().isoformat()))

    def score() -> float:
        return client.get("/api/state").json()["agents"][0]["reputation"]["read"]

    # A suspension must be visible at once, so the score that explains it is shown too.
    assert score() == shown
    with db.write() as connection:
        connection.execute("UPDATE jobs SET finished_at = ?", (clock.now().isoformat(),))
    assert score() == 50 + delta
