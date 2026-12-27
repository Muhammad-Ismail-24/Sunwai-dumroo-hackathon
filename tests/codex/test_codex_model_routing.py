"""Pacing, rate limits and switching between models, all against a fake Gemini."""

from collections.abc import Callable
from unittest.mock import MagicMock

import pytest
from google.genai import errors
from pydantic import BaseModel

from sunwai import config, llm


class _Answer(BaseModel):
    answer: str


FIRST, SECOND, THIRD = [name for name, _ in config.LLM_MODELS]


def limit_error(period: str | None, delay: str | None = None) -> errors.ClientError:
    """Build a 429 shaped like the ones Google sends."""
    details = []
    if period:
        details.append({"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [
            {"quotaId": f"GenerateRequests{period}PerProjectPerModel-FreeTier"}]})
    if delay:
        details.append({"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay})
    return errors.ClientError(429, {"error": {"code": 429, "message": "quota", "details": details}})


@pytest.fixture
def gemini(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    """Give each model a list of replies: an error to raise or text to return. Records calls."""
    script: dict[str, list] = {"calls": []}

    def generate_content(model: str, contents: str, config: object) -> MagicMock:
        script["calls"].append(model)
        script.setdefault("timeouts", {})[model] = config.http_options.timeout
        replies = script.get(model, [])
        reply = replies.pop(0) if len(replies) > 1 else (replies[0] if replies else '{"answer":"ok"}')
        if isinstance(reply, Exception):
            raise reply
        return MagicMock(text=reply)

    factory = MagicMock()
    factory.return_value.__enter__.return_value.models.generate_content = generate_content
    monkeypatch.setattr(llm.genai, "Client", factory)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-api-key")
    monkeypatch.setattr(config, "LLM_MODE", "auto")
    return script


def ask(prompt: str = "prompt") -> str:
    return llm.ask_json(prompt, _Answer, "test").answer


def test_model_order_and_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    assert config.LLM_MODELS == (
        ("gemini-3.5-flash-lite", 12), ("gemini-3.1-flash-lite", 12), ("gemma-4-31b-it", 15))
    assert llm._models() == list(config.LLM_MODELS)
    monkeypatch.setattr(config, "GEMINI_MODEL", THIRD)
    assert [name for name, _ in llm._models()] == [THIRD, FIRST, SECOND]
    monkeypatch.setattr(config, "GEMINI_MODEL", "other-model")
    assert llm._models()[0] == ("other-model", config.LLM_DEFAULT_RPM)
    assert len(llm._models()) == 4


def test_each_model_is_paced_separately(clock) -> None:
    llm._wait_turn("a", 12)
    llm._wait_turn("b", 15)
    assert clock.waits == []
    llm._wait_turn("a", 12)
    assert clock.waits == [5]
    clock.now += 60
    llm._wait_turn("a", 12)
    llm._wait_turn("b", 15)
    llm._wait_turn("b", 15)
    assert clock.waits == [5, 4]


def test_real_requests_are_paced(gemini, clock) -> None:
    for number in range(4):
        ask(f"prompt {number}")
    assert clock.waits == [5, 5, 5]


@pytest.mark.parametrize("delay, wait", [("34.5s", 34.5), (None, 60), ("junk", 60)])
def test_minute_limit_waits_and_keeps_the_same_model(gemini, clock, delay, wait) -> None:
    gemini[FIRST] = [limit_error("PerMinute", delay), '{"answer":"ok"}']
    assert ask() == "ok"
    assert gemini["calls"] == [FIRST, FIRST]
    assert clock.waits == [wait]


@pytest.mark.parametrize("period", ["PerMinute", None])
def test_after_three_waits_the_next_model_is_used(gemini, clock, period) -> None:
    gemini[FIRST] = [limit_error(period, "20s")]
    assert ask() == "ok"
    assert gemini["calls"] == [FIRST] * 4 + [SECOND]
    assert clock.waits == [20, 20, 20]


def test_daily_limit_switches_at_once_for_the_rest_of_the_run(gemini, clock, monkeypatch) -> None:
    switches: list[tuple] = []
    monkeypatch.setattr(llm, "on_switch", lambda *args: switches.append(args))
    gemini[FIRST] = [limit_error("PerDay", "50000s")]
    assert ask("one") == ask("two") == "ok"
    assert gemini["calls"] == [FIRST, SECOND, SECOND]
    assert clock.waits == [5]  # Only the normal pacing of the second model.
    assert switches == [(FIRST, SECOND, "daily limit reached")]
    assert llm.answers_by_model == {SECOND: 2}


@pytest.mark.parametrize("status", [400, 404])
def test_unknown_model_or_rejected_settings_use_the_next_model(gemini, clock, status) -> None:
    gemini[FIRST] = [errors.ClientError(status, {"message": "no"})]
    assert ask() == "ok"
    assert gemini["calls"] == [FIRST, SECOND] and clock.waits == []


def test_a_missing_model_is_not_asked_again(gemini) -> None:
    gemini[FIRST] = [errors.ClientError(404, {"message": "no"})]
    ask("one"), ask("two")
    assert gemini["calls"].count(FIRST) == 1


@pytest.mark.parametrize("make_error", [
    lambda: errors.ClientError(401, {"message": "fake-api-key"}),
    lambda: errors.ClientError(403, {"message": "fake-api-key"}),
    # Google really reports a wrong key as a 400 with this reason.
    lambda: errors.ClientError(400, {"error": {"message": "x", "details": [{"reason": "API_KEY_INVALID"}]}}),
])
def test_invalid_key_stops_at_once(gemini, make_error: Callable[[], Exception]) -> None:
    gemini[FIRST] = [make_error()]
    with pytest.raises(llm.LLMKeyError, match="API key") as error:
        ask()
    assert gemini["calls"] == [FIRST]
    assert "fake-api-key" not in str(error.value)
    assert isinstance(error.value, llm.LLMError)


def test_all_models_failing_raises_llm_error(gemini) -> None:
    for name in (FIRST, SECOND, THIRD):
        gemini[name] = [limit_error("PerDay")]
    for _ in range(2):
        with pytest.raises(llm.LLMError, match="daily limit"):
            ask()
    assert gemini["calls"] == [FIRST, SECOND, THIRD]  # The second request asked nobody.
    assert not config.LLM_CACHE_PATH.exists()


def test_cache_is_used_before_any_model(gemini, clock) -> None:
    assert ask() == ask() == "ok"
    assert gemini["calls"] == [FIRST] and clock.waits == []
    assert llm.answers_by_model == {FIRST: 1}


def test_slow_model_gets_a_longer_timeout(gemini) -> None:
    """Gemma took 50 seconds in a real call, so the normal limit would always cut it off."""
    for name in (FIRST, SECOND):
        gemini[name] = [limit_error("PerDay")]
    ask()
    assert gemini["timeouts"] == {FIRST: 20_000, SECOND: 20_000, THIRD: 90_000}


def test_every_model_must_pass_validation(gemini) -> None:
    gemini[FIRST] = [limit_error("PerDay")]
    gemini[SECOND] = ['{"wrong":"shape"}']
    with pytest.raises(llm.LLMError, match="invalid JSON"):
        ask()
    assert not llm.answers_by_model and not config.LLM_CACHE_PATH.exists()
