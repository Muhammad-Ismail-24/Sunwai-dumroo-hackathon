"""Exercise database isolation, clock offsets, and the event cursor."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sunwai import clock, db, eventlog


def _record_in_other_db(path: Path) -> None:
    assert [event["kind"] for event in eventlog.recent()] == ["main"]
    with db.use_database(path):
        db.create_schema()
        clock.advance(4)
        eventlog.log("worker", "Worker used a separate database")
    assert [event["kind"] for event in eventlog.recent()] == ["main"]


def test_database_isolation_and_thread_local_connections(tmp_path: Path) -> None:
    other_path = tmp_path / "other.db"
    main_connection = db.connect()
    assert main_connection is db.connect()
    assert main_connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    eventlog.log("main", "Main thread used the default database")
    with ThreadPoolExecutor(max_workers=1) as workers:
        workers.submit(_record_in_other_db, other_path).result()
        assert workers.submit(db.connect).result() is not main_connection

    assert [event["kind"] for event in eventlog.recent()] == ["main"]
    with db.use_database(other_path):
        assert [event["kind"] for event in eventlog.recent()] == ["worker"]
        assert clock.now() >= datetime.now(UTC) + timedelta(hours=3, minutes=59)
    assert db.connect() is main_connection
    assert clock.now() < datetime.now(UTC) + timedelta(minutes=1)


def test_demo_clock_accumulates_offset_and_schema_reset_clears_it() -> None:
    before = datetime.now(UTC)
    clock.advance(2.5)
    clock.advance(1)
    result = clock.now()
    assert result.tzinfo is UTC
    assert before + timedelta(hours=3.5) <= result <= datetime.now(UTC) + timedelta(hours=3.5)
    eventlog.log("reset", "This event should disappear after reset")
    db.create_schema()
    assert before <= clock.now() <= datetime.now(UTC)
    assert eventlog.recent() == []


def test_event_log_returns_details_and_paginates_oldest_first() -> None:
    eventlog.log("assigned", "Agent was available", agent_id="a", data={"rank": 12})
    eventlog.log("verified", "Work passed", job_id="j", complaint_id="c")
    first, second = eventlog.recent()
    assert eventlog.recent(limit=1) == [first]
    assert eventlog.recent(after_id=first["id"]) == [second]
    assert eventlog.recent(after_id=second["id"]) == []
    assert first["reason"] == "Agent was available"
    assert first["agent_id"] == "a"
    assert first["data"] == {"rank": 12}
    assert datetime.fromisoformat(first["created_at"]).utcoffset() == timedelta(0)
    assert (second["job_id"], second["complaint_id"], second["data"]) == ("j", "c", {})


def test_nested_event_write_rolls_back_with_outer_write() -> None:
    with pytest.raises(ValueError, match="abort"):
        with db.write():
            eventlog.log("assigned", "This assignment was interrupted")
            raise ValueError("abort")
    assert eventlog.recent() == []
