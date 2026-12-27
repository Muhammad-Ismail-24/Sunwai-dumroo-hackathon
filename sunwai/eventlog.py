"""Store decision events and read them in cursor order."""

import json
from typing import Any

from . import clock, db


def log(
    kind: str,
    reason: str,
    *,
    agent_id: str | None = None,
    complaint_id: str | None = None,
    job_id: str | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    """Append an event with its reason, references, and optional details."""
    data_json = json.dumps(data if data is not None else {}, ensure_ascii=False)
    with db.write() as connection:
        connection.execute(
            "INSERT INTO events (created_at, kind, agent_id, complaint_id, job_id, reason, data_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (clock.now().isoformat(), kind, agent_id, complaint_id, job_id, reason, data_json),
        )


def recent(limit: int = 100, after_id: int = 0) -> list[dict]:
    """Return up to limit events after the given ID, oldest first, with decoded data."""
    rows = db.connect().execute(
        "SELECT * FROM events WHERE id > ? ORDER BY id LIMIT ?", (after_id, limit)
    )
    events = []
    for row in rows:
        event = dict(row)
        event["data"] = json.loads(event.pop("data_json"))
        events.append(event)
    return events
