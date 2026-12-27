"""Verify how the cache warmer resumes after an interrupted run."""

import json

import pytest
from pydantic import BaseModel

from sunwai import cli, config, llm
from sunwai.commands import llm_tools
from sunwai.contracts import Facts
from sunwai.datagen import Dataset, generate


def test_warm_cache_resumes_and_uses_extracted_category(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    complaint = generate().complaints[0]
    dataset = Dataset(complaints=[complaint], hidden_tests=[], truth={})
    calls: list[str] = []
    interrupted = False

    def fake_generate(prompt: str, schema: type[BaseModel]) -> tuple[str, str]:
        nonlocal interrupted
        calls.append(prompt)
        if len(calls) == 2 and not interrupted:
            interrupted = True
            raise KeyboardInterrupt
        if schema is Facts:
            return llm.fallback_reader(complaint.text).model_dump_json(), "model-a"
        return json.dumps({"action": "Ask staff to review the report."}), "model-a"

    monkeypatch.setattr(config, "LLM_MODE", "auto")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-api-key")
    monkeypatch.setattr(llm, "_generate", fake_generate)
    monkeypatch.setattr(llm_tools, "generate", lambda: dataset)

    assert cli.main(["warm-cache"]) == 130
    assert cli.main(["warm-cache"]) == 0
    assert len(calls) == 4
    assert calls[1] == calls[2]
    assert calls[3].startswith(f"Category: {llm.fallback_reader(complaint.text).category.value}.")
    assert cli.main(["warm-cache"]) == 0
    assert len(calls) == 4
    output = capsys.readouterr().out
    assert "2 reader, 1 resolver" in output
    assert "New answers by model: model-a 2" in output
    assert "New answers by model: none" in output.splitlines()[-1]


def test_warm_cache_stops_at_once_on_an_invalid_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[str] = []

    def bad_key(prompt: str, schema: type[BaseModel]) -> tuple[str, str]:
        calls.append(prompt)
        raise llm.LLMKeyError("Gemini refused the API key")

    monkeypatch.setattr(config, "LLM_MODE", "auto")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "fake-api-key")
    monkeypatch.setattr(llm, "_generate", bad_key)
    assert cli.main(["warm-cache"]) == 1
    assert len(calls) == 1
    assert "refused the API key" in capsys.readouterr().err


def test_warm_cache_prints_model_switches(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(llm_tools, "generate", lambda: Dataset(complaints=[], hidden_tests=[], truth={}))
    assert cli.main(["warm-cache"]) == 0
    llm.on_switch("model-a", "model-b", "daily limit reached")
    assert "Switched from model-a to model-b: daily limit reached" in capsys.readouterr().out
