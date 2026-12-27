"""Prevent live Gemini calls and keep the demo cache untouched in tests."""

from collections import Counter
from pathlib import Path

import pytest

from sunwai import config, llm


@pytest.fixture(autouse=True)
def isolate_gemini(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Block the SDK client unless a test replaces it with a fake."""
    def unexpected_client(*args: object, **kwargs: object) -> None:
        pytest.fail("A test tried to create a real Gemini client")

    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "LLM_CACHE_PATH", tmp_path / "llm_cache.json")
    monkeypatch.setattr(llm.genai, "Client", unexpected_client)


class FakeClock:
    """Time that moves only when the code sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.waits: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Never really sleep, and forget what earlier tests did with each model."""
    fake = FakeClock()
    monkeypatch.setattr(llm.time, "monotonic", lambda: fake.now)
    monkeypatch.setattr(llm.time, "sleep", fake.sleep)
    monkeypatch.setattr(config, "GEMINI_MODEL", "")
    monkeypatch.setattr(llm, "_next_turn", {})
    monkeypatch.setattr(llm, "_unusable", set())
    monkeypatch.setattr(llm, "answers_by_model", Counter())
    monkeypatch.setattr(llm, "on_switch", lambda *args: None)
    return fake
