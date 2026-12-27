"""SQLite schema, thread-local connections, and serialized writes."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import RLock, local

from . import config

_database: ContextVar[Path | None] = ContextVar("database", default=None)
_thread = local()
_write_lock = RLock()

_SCHEMA = """
DROP TABLE IF EXISTS settings;
DROP TABLE IF EXISTS events;
DROP TABLE IF EXISTS reviews;
DROP TABLE IF EXISTS receipts;
DROP TABLE IF EXISTS steps;
DROP TABLE IF EXISTS jobs;
DROP TABLE IF EXISTS hidden_tests;
DROP TABLE IF EXISTS complaints;
DROP TABLE IF EXISTS nonces;
DROP TABLE IF EXISTS reputation_events;
DROP TABLE IF EXISTS reputation;
DROP TABLE IF EXISTS agents;
DROP TABLE IF EXISTS owners;

CREATE TABLE owners (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    public_key TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0,
    blocked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE agents (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    profile_json TEXT NOT NULL,
    status TEXT NOT NULL,
    status_before_pause TEXT,
    trials_passed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE reputation (
    agent_id TEXT NOT NULL,
    skill TEXT NOT NULL,
    score REAL NOT NULL,
    review_total REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, skill)
);
CREATE TABLE reputation_events (
    id INTEGER PRIMARY KEY,
    agent_id TEXT NOT NULL,
    skill TEXT NOT NULL,
    delta REAL NOT NULL,
    score_after REAL NOT NULL,
    reason TEXT NOT NULL,
    job_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE nonces (
    sender_id TEXT NOT NULL,
    nonce TEXT NOT NULL,
    seen_at TEXT NOT NULL,
    PRIMARY KEY (sender_id, nonce)
);
CREATE TABLE complaints (
    id TEXT PRIMARY KEY NOT NULL,
    text TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    forgotten INTEGER NOT NULL DEFAULT 0,
    needs_human INTEGER NOT NULL DEFAULT 0,
    last_activity_at TEXT NOT NULL,
    facts_json TEXT,
    priority_json TEXT,
    resolution_json TEXT
);
CREATE TABLE hidden_tests (
    complaint_id TEXT PRIMARY KEY NOT NULL,
    text TEXT NOT NULL,
    truth_json TEXT NOT NULL
);
CREATE TABLE jobs (
    id TEXT PRIMARY KEY NOT NULL,
    complaint_id TEXT NOT NULL,
    is_test INTEGER NOT NULL DEFAULT 0,
    lead_agent_id TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE steps (
    id TEXT PRIMARY KEY NOT NULL,
    job_id TEXT NOT NULL,
    skill TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'assigned',
    result_json TEXT,
    check_json TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE TABLE receipts (
    id TEXT PRIMARY KEY NOT NULL,
    job_id TEXT NOT NULL,
    skill TEXT NOT NULL,
    receipt_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE reviews (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL,
    reviewer_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    stars INTEGER NOT NULL,
    comment TEXT NOT NULL DEFAULT '',
    effect REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (job_id, reviewer_id, subject_id)
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    kind TEXT NOT NULL,
    agent_id TEXT,
    complaint_id TEXT,
    job_id TEXT,
    reason TEXT NOT NULL,
    data_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE settings (
    key TEXT PRIMARY KEY NOT NULL,
    value TEXT NOT NULL
);
"""


def _connections() -> dict[Path, sqlite3.Connection]:
    if not hasattr(_thread, "connections"):
        _thread.connections = {}
    return _thread.connections


def connect() -> sqlite3.Connection:
    """Get this thread's connection to the selected database."""
    path = _database.get() or config.DB_PATH.resolve()
    connections = _connections()
    if path not in connections:
        with _write_lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(path)
            try:
                connection.execute("PRAGMA journal_mode = WAL")
            except sqlite3.Error:
                connection.close()
                raise
            connection.row_factory = sqlite3.Row
            connections[path] = connection
    return connections[path]


@contextmanager
def use_database(path: Path) -> Iterator[None]:
    """Select a database for this context and close a newly opened connection on exit."""
    path = path.resolve()
    connections = _connections()
    already_open = path in connections
    token = _database.set(path)
    try:
        yield
    finally:
        _database.reset(token)
        if not already_open and path in connections:
            connections.pop(path).close()


@contextmanager
def write() -> Iterator[sqlite3.Connection]:
    """Serialize writes and undo changes if the block raises."""
    with _write_lock:
        connection = connect()
        if connection.in_transaction:
            connection.execute("SAVEPOINT sunwai_write")
            try:
                yield connection
            except BaseException:
                connection.execute("ROLLBACK TO sunwai_write")
                raise
            finally:
                connection.execute("RELEASE sunwai_write")
        else:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                yield connection


def create_schema() -> None:
    """Replace the selected database's Sunwai tables with empty ones."""
    with _write_lock:
        connection = connect()
        if connection.in_transaction:
            raise RuntimeError("create_schema() requires its own transaction")
        with connection:
            connection.executescript(f"BEGIN IMMEDIATE;\n{_SCHEMA}")
