"""Real attacks on the real network code, each in its own temporary database.

Attacks act only through signed messages. They read the database for the report but never write to it.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from .. import db, pipeline, seed
from ..contracts import AttackStep, NetworkReply

ROGUE_OWNER = "quickfix"


@contextmanager
def arena() -> Iterator[None]:
    """Fresh demo data in a temporary database, so the live demo is never touched."""
    with TemporaryDirectory(prefix="sunwai-attack-") as folder, db.use_database(Path(folder) / "attack.db"):
        seed.reset_demo()
        try:
            yield
        finally:
            seed.close_session()


def step(tried: str, reply: NetworkReply) -> AttackStep:
    """Record what was tried and exactly what the network answered."""
    return AttackStep(tried=tried, response=reply.reason, blocked=not reply.ok)


def got_through(steps: list[AttackStep]) -> list[str]:
    """Every try that the network accepted."""
    return [each.tried for each in steps if not each.blocked]


def process_until(is_done: Callable[[], object]) -> None:
    """Let the honest agents work through the queue until something has happened."""
    rows = db.connect().execute("SELECT id FROM complaints ORDER BY submitted_at, id").fetchall()
    for row in rows:
        if is_done():
            return
        pipeline.process(row["id"])
    if not is_done():
        raise RuntimeError("The honest agents did not do the work this attack needs")
