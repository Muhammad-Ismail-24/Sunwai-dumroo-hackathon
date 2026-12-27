"""UTC clock with a demo offset stored in the selected database."""

import sqlite3
from datetime import UTC, datetime, timedelta

from . import db

_OFFSET_KEY = "clock_offset_hours"


def _offset(connection: sqlite3.Connection) -> float:
    row = connection.execute("SELECT value FROM settings WHERE key = ?", (_OFFSET_KEY,)).fetchone()
    return float(row["value"]) if row else 0.0


def now() -> datetime:
    """Return the current UTC time plus the database's demo offset."""
    return datetime.now(UTC) + timedelta(hours=_offset(db.connect()))


def advance(hours: float) -> None:
    """Add hours to the selected database's demo clock."""
    with db.write() as connection:
        offset = _offset(connection) + hours
        connection.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_OFFSET_KEY, str(offset)),
        )
