"""Keep tests offline and give each test an empty database."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from sunwai import config, db


@pytest.fixture(autouse=True)
def fresh_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Use a temporary database, including as the default for worker threads."""
    path = tmp_path / "test.db"
    monkeypatch.setenv("LLM_MODE", "offline")
    monkeypatch.setattr(config, "LLM_MODE", "offline")
    monkeypatch.setattr(config, "DB_PATH", path)
    with db.use_database(path):
        db.create_schema()
        yield path
