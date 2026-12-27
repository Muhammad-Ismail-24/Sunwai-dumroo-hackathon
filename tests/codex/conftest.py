"""Prevent live Gemini calls and keep the demo cache untouched in tests."""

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
