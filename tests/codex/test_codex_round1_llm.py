"""Verify caching and the mocked Google Gen AI request path."""

from importlib import import_module
from unittest.mock import MagicMock

import pytest
from google.genai import errors
from pydantic import BaseModel

from sunwai import config, llm


class _Answer(BaseModel):
    answer: str


class _OtherAnswer(BaseModel):
    answer: str


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Provide fake SDK results without calling Gemini."""
    client_factory = MagicMock()
    client = client_factory.return_value.__enter__.return_value
    client.models.generate_content.return_value.text = '{"answer":"first"}'
    monkeypatch.setattr(llm.genai, "Client", client_factory)
    monkeypatch.setattr(llm, "_wait_turn", lambda *args: None)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-api-key")
    monkeypatch.setattr(config, "LLM_MODE", "auto")
    return client.models.generate_content


def test_cache_hit_needs_no_key_and_checks_full_prompt_and_schema(
    model: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert llm.ask_json("some prompt", _Answer, "test").answer == "first"
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    assert llm.ask_json("some prompt", _Answer, "test").answer == "first"
    for prompt, schema in [("some prompt!", _Answer), ("some prompt", _OtherAnswer)]:
        with pytest.raises(llm.LLMUnavailable):
            llm.ask_json(prompt, schema, "test")
    monkeypatch.setattr(config, "LLM_MODE", "offline")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-api-key")
    assert llm.ask_json("some prompt", _Answer, "test").answer == "first"
    with pytest.raises(llm.LLMUnavailable):
        llm.ask_json("new prompt", _Answer, "test")
    assert model.call_count == 1


def test_live_mode_bypasses_cache(model: MagicMock, monkeypatch: pytest.MonkeyPatch) -> None:
    assert llm.ask_json("prompt", _Answer, "test").answer == "first"
    monkeypatch.setattr(config, "LLM_MODE", "live")
    model.return_value.text = '{"answer":"live"}'
    assert llm.ask_json("prompt", _Answer, "test").answer == "live"
    assert model.call_count == 2


@pytest.mark.parametrize("text", ["invalid JSON", "{}", '{"answer":1}', None])
def test_invalid_response_raises_llm_error(text: str | None, model: MagicMock) -> None:
    model.return_value.text = text
    with pytest.raises(llm.LLMError, match="invalid JSON"):
        llm.ask_json("prompt", _Answer, "test")
    assert model.call_count == 1
    assert not config.LLM_CACHE_PATH.exists()


def test_rate_limit_and_server_error_retry_then_success(
    model: MagicMock, clock
) -> None:
    model.side_effect = [
        errors.ClientError(429, {"message": "rate limited"}),
        errors.ServerError(503, {"message": "unavailable"}),
        model.return_value,
    ]
    assert llm.ask_json("prompt", _Answer, "test").answer == "first"
    assert model.call_count == 3
    assert clock.waits == [60, 1]  # No delay given for the 429, then the first server error wait.
    request = model.call_args.kwargs["config"]
    assert request.temperature == 0
    assert request.response_mime_type == "application/json"
    assert request.response_json_schema == _Answer.model_json_schema()
    options = llm.genai.Client.call_args.kwargs["http_options"]
    assert options.timeout > 0 and options.retry_options.attempts == 1


def test_exhausted_retries_report_status_without_api_key(
    model: MagicMock
) -> None:
    model.side_effect = errors.ServerError(500, {"message": "fake-api-key"})
    with pytest.raises(llm.LLMError, match=r"HTTP 500") as error:
        llm.ask_json("prompt", _Answer, "test")
    assert "fake-api-key" not in str(error.value)
    assert model.call_count == 3 * len(config.LLM_MODELS)


@pytest.fixture(params=["httpx", "httpx2"])
def timeout(request: pytest.FixtureRequest) -> Exception:
    """The error for a lost connection. Older google-genai versions use httpx, newer ones httpx2."""
    if request.param == "httpx2":
        pytest.importorskip("httpx2")
    return import_module(request.param).ReadTimeout("synthetic timeout")


def test_timeout_is_retried(model: MagicMock, clock, timeout: Exception) -> None:
    model.side_effect = [timeout, model.return_value]
    assert llm.ask_json("prompt", _Answer, "test").answer == "first"
    assert clock.waits == [1]


def test_endless_timeouts_raise_llm_error(model: MagicMock, timeout: Exception) -> None:
    model.side_effect = timeout
    with pytest.raises(llm.LLMError, match="lost the connection"):
        llm.ask_json("prompt", _Answer, "test")
    assert model.call_count == 3 * len(config.LLM_MODELS)
