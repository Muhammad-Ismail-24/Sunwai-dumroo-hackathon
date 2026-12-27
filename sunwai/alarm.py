"""Our bonus: an alarm for complaints that everyone has forgotten."""

import json
import sqlite3
from datetime import datetime, timedelta

from . import clock, config, db, eventlog, pipeline  # Importing pipeline connects the recall.
from .contracts import ComplaintStatus, Skill
from .network import registry, trust

_WITH_A_HUMAN = (ComplaintStatus.AWAITING_APPROVAL.value, ComplaintStatus.ESCALATED.value)


def _limit(complaint: sqlite3.Row) -> int:
    """How many quiet hours this complaint may have."""
    scored = complaint["priority_json"]
    return config.FORGOTTEN_HOURS[json.loads(scored)["level"] if scored else "unscored"]


def _held_step(complaint_id: str) -> sqlite3.Row | None:
    return db.connect().execute(
        "SELECT steps.* FROM steps JOIN jobs ON jobs.id = steps.job_id "
        "WHERE jobs.complaint_id = ? AND jobs.is_test = 0 AND steps.status = 'assigned'",
        (complaint_id,)).fetchone()


def _flag(complaint: sqlite3.Row, hours: int) -> None:
    """Mark one complaint and say who was holding it. Only an agent holding a step is blamed."""
    step = _held_step(complaint["id"])
    if step:
        holder = f"{registry.get_agent(step['agent_id']).name} is holding the {step['skill']} step"
    elif complaint["status"] in _WITH_A_HUMAN:
        holder = "a human is holding it, so no agent is blamed"
    else:
        holder = "nobody has picked it up, so no agent is blamed"
    with db.write() as connection:
        connection.execute("UPDATE complaints SET forgotten = 1, needs_human = 1 WHERE id = ?",
                           (complaint["id"],))
        eventlog.log("forgotten", f"Nothing has happened for more than {hours} hours: {holder}",
                     agent_id=step["agent_id"] if step else None, complaint_id=complaint["id"])
        if step:
            trust.apply(step["agent_id"], Skill(step["skill"]), config.REP_FORGOTTEN,
                        "Let an assigned complaint go forgotten", step["job_id"])


def check_forgotten() -> list[str]:
    """Flag complaints that have been quiet for too long. Each is flagged only once."""
    flagged = []
    with db.write() as connection:
        rows = connection.execute(
            "SELECT * FROM complaints WHERE status != 'approved' AND forgotten = 0 "
            "ORDER BY submitted_at, id").fetchall()
        for complaint in rows:
            quiet = clock.now() - datetime.fromisoformat(complaint["last_activity_at"])
            if quiet > timedelta(hours=_limit(complaint)):
                _flag(complaint, _limit(complaint))
                flagged.append(complaint["id"])
    return flagged
