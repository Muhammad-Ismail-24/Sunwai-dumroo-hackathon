"""HTTP routes and read-only database views for the Sunwai dashboard."""

import json
import logging
import mimetypes
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import copy_context
from datetime import datetime, timedelta
from threading import Lock, Thread
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field, FiniteFloat
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import clock, config, db, eventlog
from .contracts import AttackReport, ComplaintStatus, Model, Skill, StepStatus
from .services import Services, real_services

_logger = logging.getLogger(__name__)
_MAX_COMPLAINT_LENGTH = 2_000
_VISIBLE_JOB = "(j.is_test = 0 OR j.finished_at IS NOT NULL)"
_REAL_COMPLAINT = (
    "NOT EXISTS (SELECT 1 FROM hidden_tests AS h WHERE h.complaint_id = c.id)"
)
_FIRST_HIDDEN_EVENT = """
    WITH links AS (
        SELECT e.id, e.job_id, e.complaint_id,
            json_extract(e.data_json, '$.job_id') AS data_job_id,
            json_extract(e.data_json, '$.complaint_id') AS data_complaint_id,
            s.job_id AS step_job_id, r.job_id AS receipt_job_id
        FROM events AS e
        LEFT JOIN steps AS s ON s.id = json_extract(e.data_json, '$.step_id')
        LEFT JOIN receipts AS r ON r.id = json_extract(e.data_json, '$.receipt_id')
    ), unrevealed_complaints AS (
        SELECT complaint_id FROM jobs WHERE is_test = 1 AND finished_at IS NULL
        UNION
        SELECT h.complaint_id FROM hidden_tests AS h WHERE NOT EXISTS (
            SELECT 1 FROM jobs AS j
            WHERE j.complaint_id = h.complaint_id AND j.is_test = 1 AND j.finished_at IS NOT NULL
        )
    )
    SELECT MIN(e.id) FROM links AS e
    WHERE EXISTS (
        SELECT 1 FROM jobs AS j
        WHERE j.is_test = 1 AND j.finished_at IS NULL
        AND j.id IN (e.job_id, e.data_job_id, e.step_job_id, e.receipt_job_id)
    ) OR EXISTS (
        SELECT 1 FROM unrevealed_complaints AS h
        WHERE h.complaint_id IN (e.complaint_id, e.data_complaint_id)
        AND NOT EXISTS (
            SELECT 1 FROM jobs AS j WHERE j.is_test = 1 AND j.complaint_id = h.complaint_id
            AND j.id IN (e.job_id, e.data_job_id, e.step_job_id, e.receipt_job_id)
        )
    )
"""

# Points from a hidden test that is still open are held back, or a jump of 3 would give it away.
# A suspended agent shows its real score at once, because a person must see why it was stopped.
_VISIBLE_SCORES = """
    SELECT r.agent_id, r.skill, ROUND(r.score - COALESCE((
        SELECT SUM(e.delta) FROM reputation_events AS e JOIN jobs AS j ON j.id = e.job_id
        WHERE e.agent_id = r.agent_id AND e.skill = r.skill
        AND j.is_test = 1 AND j.finished_at IS NULL AND a.status != 'suspended'
    ), 0), 4) AS score
    FROM reputation AS r JOIN agents AS a ON a.id = r.agent_id ORDER BY r.skill
"""


class _NewComplaint(Model):
    text: str = Field(max_length=_MAX_COMPLAINT_LENGTH)


class _Rework(Model):
    bad_skill: Skill
    reason: str


class _AdvanceClock(Model):
    hours: FiniteFloat


class _RunWorker:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.lock = Lock()
        self.thread: Thread | None = None

    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> None:
        with self.lock:
            if self.running():
                raise HTTPException(409, "Processing is already running")
            context = copy_context()
            self.thread = Thread(target=context.run, args=(self._process,), name="sunwai-run", daemon=True)
            self.thread.start()

    def reset(self) -> None:
        with self.lock:
            if self.running():
                raise HTTPException(409, "Wait for processing to finish before resetting")
            self.services.reset_demo()

    def _process(self) -> None:
        try:
            self.services.process_all()
        except Exception as error:
            _logger.exception("The Sunwai processing worker crashed")
            eventlog.log("llm_error", f"Complaint processing stopped after a {type(error).__name__}.")


@contextmanager
def _snapshot() -> Iterator[sqlite3.Connection]:
    connection = db.connect()
    connection.execute("BEGIN")
    try:
        yield connection
    finally:
        connection.rollback()


def _last_visible_event(connection: sqlite3.Connection) -> int:
    # Keep the cursor before the first hidden row so the client can receive it later.
    boundary = connection.execute(_FIRST_HIDDEN_EVENT).fetchone()[0]
    return connection.execute(
        "SELECT COALESCE(MAX(id), 0) FROM events WHERE ? IS NULL OR id < ?",
        (boundary, boundary),
    ).fetchone()[0]


def _row_json(row: sqlite3.Row, *keys: str) -> dict[str, Any]:
    result = dict(row)
    for key in keys:
        raw = result.pop(f"{key}_json")
        result[key] = json.loads(raw) if raw is not None else None
    return result


def _agent_states(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    reputation: dict[str, dict[str, float]] = defaultdict(dict)
    for row in connection.execute(_VISIBLE_SCORES):
        reputation[row["agent_id"]][row["skill"]] = row["score"]
    load = dict(connection.execute(
        "SELECT s.agent_id, COUNT(DISTINCT j.id) FROM steps AS s JOIN jobs AS j ON j.id = s.job_id "
        "WHERE s.status = ? AND j.finished_at IS NULL AND j.is_test = 0 GROUP BY s.agent_id",
        (StepStatus.ASSIGNED.value,),
    ))
    rows = connection.execute(
        "SELECT a.id, a.name, a.status, a.profile_json, COALESCE(o.name, a.owner_id) AS owner "
        "FROM agents AS a LEFT JOIN owners AS o ON o.id = a.owner_id ORDER BY a.id"
    )
    agents = []
    for row in rows:
        agent = _row_json(row, "profile")
        profile = agent.pop("profile")
        agents.append({
            **agent,
            "skills": profile["skills"],
            "permissions": profile["permissions"],
            "description": profile["description"],
            "reputation": reputation.get(row["id"], {}),
            "active_jobs": load.get(row["id"], 0),
        })
    return agents


def _complaint_summary(complaint: dict[str, Any], now: datetime) -> dict[str, Any]:
    facts = complaint["facts"] or {}
    priority = complaint["priority"] or {}
    resolution = complaint["resolution"] or {}
    submitted_at = datetime.fromisoformat(complaint["submitted_at"])
    return {
        "id": complaint["id"],
        "text": complaint["text"],
        "category": facts.get("category", ""),
        "status": complaint["status"],
        "score": priority.get("score"),
        "level": priority.get("level", ""),
        "waiting_days": max(0, (now - submitted_at).days),
        "forgotten": bool(complaint["forgotten"]),
        "needs_human": bool(complaint["needs_human"]),
        "department": resolution.get("department", ""),
    }


def _state(services: Services, worker: _RunWorker) -> dict[str, Any]:
    with _snapshot() as connection:
        now = clock.now()
        complaints = [
            _complaint_summary(_row_json(row, "facts", "priority", "resolution"), now)
            for row in connection.execute(
                f"SELECT c.* FROM complaints AS c WHERE {_REAL_COMPLAINT} ORDER BY c.id"
            )
        ]
        complaints.sort(key=lambda item: (item["score"] is None, -(item["score"] or 0)))
        counts = Counter(item["status"] for item in complaints)
        return {
            "stopped": services.is_stopped(),
            "running": worker.running(),
            "llm_mode": config.LLM_MODE,
            "pace": config.PACE,
            "now": now.isoformat().replace("+00:00", "Z"),
            "agents": _agent_states(connection),
            "complaints": complaints,
            "counts": {status.value: counts[status.value] for status in ComplaintStatus},
            "last_event_id": _last_visible_event(connection),
        }


def _completed_test(connection: sqlite3.Connection, complaint_id: str) -> dict[str, Any] | None:
    row = connection.execute(
        "SELECT h.complaint_id AS id, h.text, j.status, j.finished_at AS last_activity_at, "
        "COALESCE(s.value, j.created_at) AS submitted_at "
        "FROM jobs AS j JOIN hidden_tests AS h ON h.complaint_id = j.complaint_id "
        "LEFT JOIN settings AS s ON s.key = 'submitted_at:' || h.complaint_id "
        "WHERE h.complaint_id = ? AND j.is_test = 1 AND j.finished_at IS NOT NULL "
        "ORDER BY j.finished_at DESC, j.id LIMIT 1",
        (complaint_id,),
    ).fetchone()
    if row is None:
        return None
    return {**dict(row), "forgotten": False, "needs_human": False,
            "facts": None, "priority": None, "resolution": None}


def _complaint_detail(complaint_id: str) -> dict[str, Any]:
    with _snapshot() as connection:
        row = connection.execute(
            f"SELECT c.* FROM complaints AS c WHERE c.id = ? AND {_REAL_COMPLAINT}", (complaint_id,)
        ).fetchone()
        complaint = (_row_json(row, "facts", "priority", "resolution") if row is not None
                     else _completed_test(connection, complaint_id))
        if complaint is None:
            raise HTTPException(404, "Complaint not found")
        steps = connection.execute(
            f"SELECT s.* FROM steps AS s JOIN jobs AS j ON j.id = s.job_id "
            f"WHERE j.complaint_id = ? AND {_VISIBLE_JOB} ORDER BY s.created_at, s.rowid",
            (complaint_id,),
        )
        receipts = connection.execute(
            f"SELECT r.receipt_json FROM receipts AS r JOIN jobs AS j ON j.id = r.job_id "
            f"WHERE j.complaint_id = ? AND {_VISIBLE_JOB} ORDER BY r.created_at, r.rowid",
            (complaint_id,),
        )
        return {
            "complaint": {
                **_complaint_summary(complaint, clock.now()),
                "submitted_at": complaint["submitted_at"],
                "last_activity_at": complaint["last_activity_at"],
            },
            "facts": complaint["facts"],
            "factors": (complaint["priority"] or {}).get("factors", []),
            "resolution": complaint["resolution"],
            "steps": [_row_json(step, "result", "check") for step in steps],
            "receipts": [json.loads(receipt["receipt_json"]) for receipt in receipts],
        }


def _require_complaint(complaint_id: str) -> None:
    if db.connect().execute(
        f"SELECT 1 FROM complaints AS c WHERE c.id = ? AND {_REAL_COMPLAINT}", (complaint_id,)
    ).fetchone() is None:
        raise HTTPException(404, "Complaint not found")


def _require_agent(agent_id: str) -> None:
    if db.connect().execute("SELECT 1 FROM agents WHERE id = ?", (agent_id,)).fetchone() is None:
        raise HTTPException(404, "Agent not found")


def _read_routes(app: FastAPI, services: Services, worker: _RunWorker) -> None:
    @app.get("/api/state")
    def state() -> dict[str, Any]:
        return _state(services, worker)

    @app.get("/api/events")
    def events(after_id: Annotated[int, Query(ge=0)] = 0) -> list[dict[str, Any]]:
        with _snapshot() as connection:
            rows = connection.execute(
                "SELECT * FROM events WHERE id > ? AND id <= ? ORDER BY id",
                (after_id, _last_visible_event(connection)),
            )
            return [_row_json(row, "data") for row in rows]

    @app.get("/api/complaints/{id}")
    def complaint_detail(id: str) -> dict[str, Any]:
        return _complaint_detail(id)


def _complaint_routes(app: FastAPI, services: Services) -> None:
    @app.post("/api/complaints")
    def add_complaint(body: _NewComplaint) -> dict[str, str]:
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "Complaint text cannot be empty")
        return {"id": services.add_complaint(text)}

    @app.post("/api/complaints/{id}/approve")
    def approve(id: str) -> dict[str, bool]:
        _require_complaint(id)
        services.approve(id)
        return {"ok": True}

    @app.post("/api/complaints/{id}/return")
    def return_complaint(id: str, body: _Rework) -> dict[str, bool]:
        _require_complaint(id)
        services.return_for_rework(id, body.bad_skill, body.reason)
        return {"ok": True}


def _control_routes(app: FastAPI, services: Services, worker: _RunWorker) -> None:
    @app.post("/api/run")
    def run() -> dict[str, bool]:
        worker.start()
        return {"ok": True}

    @app.post("/api/stop")
    def stop() -> dict[str, bool]:
        services.stop("A human stopped all work from the dashboard")
        return {"ok": True}

    @app.post("/api/resume")
    def resume() -> dict[str, bool]:
        services.resume()
        return {"ok": True}

    @app.post("/api/agents/{id}/pause")
    def pause_agent(id: str) -> dict[str, bool]:
        _require_agent(id)
        services.pause_agent(id)
        return {"ok": True}

    @app.post("/api/agents/{id}/unpause")
    def unpause_agent(id: str) -> dict[str, bool]:
        _require_agent(id)
        services.unpause_agent(id)
        return {"ok": True}

    @app.post("/api/reset")
    def reset() -> dict[str, bool]:
        worker.reset()
        return {"ok": True}


def _demo_routes(app: FastAPI, services: Services) -> None:
    attacks = {
        "impersonation": services.impersonation,
        "fake_reviews": services.fake_reviews,
        "bad_work": services.bad_work,
    }

    @app.post("/api/attacks/{name}")
    def attack(name: str) -> AttackReport:
        operation = attacks.get(name)
        if operation is None:
            raise HTTPException(404, "Attack not found")
        return operation()

    @app.post("/api/clock/advance")
    def advance_clock(body: _AdvanceClock) -> dict[str, Any]:
        with db.write():
            try:
                clock.now() + timedelta(hours=body.hours)
            except OverflowError:
                raise HTTPException(422, "Hours would put the demo clock out of range") from None
            clock.advance(body.hours)
            forgotten = services.check_forgotten()
            return {"now": clock.now().isoformat().replace("+00:00", "Z"), "forgotten": forgotten}


def _error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"detail": str(error.detail)}, error.status_code, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        message = "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors())
        return JSONResponse({"detail": message}, 422)

    @app.exception_handler(ValueError)
    async def invalid_operation(request: Request, error: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        _logger.error("Dashboard request failed with %s", type(error).__name__)
        return JSONResponse({"detail": "Internal server error"}, 500)


class _WebFiles(StaticFiles):
    """The dashboard files. The browser checks for a newer copy each time."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _set_web_types() -> None:
    """Windows can give .js files the wrong type, and then browsers refuse to run them."""
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("text/css", ".css")


def create_app(services: Services | None = None) -> FastAPI:
    """Create the dashboard API with real or explicitly supplied operations."""
    services = real_services() if services is None else services
    worker = _RunWorker(services)
    app = FastAPI(title="Sunwai")
    _error_handlers(app)
    _read_routes(app, services, worker)
    _complaint_routes(app, services)
    _control_routes(app, services, worker)
    _demo_routes(app, services)

    @app.get("/", include_in_schema=False)
    def dashboard() -> Response:
        page = config.WEB_DIR / "index.html"
        if page.is_file():
            return FileResponse(page)
        return PlainTextResponse("The Sunwai dashboard is coming soon.")

    if config.WEB_DIR.is_dir():
        _set_web_types()
        app.mount("/", _WebFiles(directory=config.WEB_DIR), name="dashboard")
    return app
