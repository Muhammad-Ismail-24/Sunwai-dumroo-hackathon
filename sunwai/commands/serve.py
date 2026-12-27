"""Serve the Sunwai dashboard on the local machine."""

from argparse import ArgumentTypeError, Namespace, _SubParsersAction

import uvicorn

from .. import config, db
from ..api import create_app
from ..services import real_services


def _database_empty() -> bool:
    connection = db.connect()
    tables = {
        row["name"] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN ('complaints', 'agents')"
        )
    }
    if tables != {"complaints", "agents"}:
        return True
    return connection.execute(
        "SELECT 1 FROM complaints UNION ALL SELECT 1 FROM agents LIMIT 1"
    ).fetchone() is None


def _seconds(text: str) -> float:
    seconds = float(text)
    if not 0 <= seconds <= 60:
        raise ArgumentTypeError("the pace must be 0 or more seconds, and at most 60")
    return seconds


def _serve(args: Namespace) -> None:
    services = real_services()
    if _database_empty():
        services.reset_demo()
    config.PACE = args.pace
    try:
        uvicorn.run(create_app(services), host="127.0.0.1", port=8000)
    finally:
        config.PACE = 0


def add_commands(subparsers: _SubParsersAction) -> None:
    """Register the local dashboard server command."""
    command = subparsers.add_parser("serve", help="Serve the Sunwai dashboard locally")
    command.add_argument("--pace", type=_seconds, default=config.SERVE_PACE,
                         help="Seconds to wait before each step, so people can follow (default: %(default)s)")
    command.set_defaults(func=_serve)
