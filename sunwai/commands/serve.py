"""Serve the Sunwai dashboard on the local machine."""

from argparse import Namespace, _SubParsersAction

import uvicorn

from .. import db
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


def _serve(args: Namespace) -> None:
    services = real_services()
    if _database_empty():
        services.reset_demo()
    uvicorn.run(create_app(services), host="127.0.0.1", port=8000)


def add_commands(subparsers: _SubParsersAction) -> None:
    """Register the local dashboard server command."""
    subparsers.add_parser("serve", help="Serve the Sunwai dashboard locally").set_defaults(func=_serve)
