"""The pause that lets people follow the live demo. It must change nothing but the time."""

from threading import Thread
from time import monotonic, sleep

import pytest

from sunwai import config, control, db, pipeline, seed
from sunwai.attacks import impersonation
from sunwai.commands import serve
from sunwai.network import trust


def rows(query: str) -> list[tuple]:
    return [tuple(row) for row in db.connect().execute(query)]


def first_complaint() -> str:
    return rows("SELECT id FROM complaints ORDER BY submitted_at, id")[0][0]


def run_in_background(monkeypatch, pace: float) -> Thread:
    """Start a slow run and wait until its first step has been given out."""
    monkeypatch.setattr(config, "PACE", pace)
    thread = Thread(target=pipeline.process_all, daemon=True)
    thread.start()
    while not rows("SELECT 1 FROM steps WHERE status = 'assigned'"):
        sleep(0.01)
    return thread


def test_results_are_the_same_with_and_without_a_pause(monkeypatch) -> None:
    results = []
    for pace in (0, 0.002):
        monkeypatch.setattr(config, "PACE", pace)
        seed.reset_demo()
        pipeline.process_all()
        results.append((
            rows("SELECT id, status, needs_human, facts_json, priority_json, resolution_json "
                 "FROM complaints ORDER BY id"),
            rows("SELECT agent_id, score FROM reputation ORDER BY agent_id"),
            rows("SELECT kind, agent_id, complaint_id FROM events ORDER BY id")))
    assert results[0] == results[1]


def test_every_step_waits_and_the_agent_already_holds_it(monkeypatch) -> None:
    seed.reset_demo()
    held = []
    monkeypatch.setattr(config, "PACE", 0.01)
    monkeypatch.setattr(pipeline, "sleep", lambda seconds: held.append(
        rows("SELECT COUNT(*) FROM steps WHERE status = 'assigned'")[0][0]))
    pipeline.process(first_complaint())
    assert len(held) >= 3 and set(held) == {1}


def test_stop_works_during_the_pause(monkeypatch) -> None:
    seed.reset_demo()
    thread = run_in_background(monkeypatch, pace=30)
    started = monotonic()
    control.stop("Pressed during the pause")
    thread.join(timeout=5)
    assert not thread.is_alive() and monotonic() - started < 1
    assert rows("SELECT DISTINCT status FROM steps") == [("discarded",)]
    assert rows("SELECT DISTINCT status FROM complaints") == [("new",)]
    assert rows("SELECT * FROM events WHERE kind = 'submitted'") == []
    monkeypatch.setattr(config, "PACE", 0)
    control.resume()
    pipeline.process_all()
    assert rows("SELECT DISTINCT status FROM complaints") == [("awaiting_approval",)]


def test_a_recall_during_the_pause_does_not_break_the_run(monkeypatch) -> None:
    seed.reset_demo()
    seed.session().random.random = lambda: 1.0
    monkeypatch.setattr(config, "PACE", 0.01)
    calls = []

    def recall_during_the_second_step(seconds: float) -> None:
        calls.append(seconds)
        if rows("SELECT 1 FROM steps WHERE skill = 'prioritise'"):
            trust.suspend("clearread", "Caught during the pause")

    monkeypatch.setattr(pipeline, "sleep", recall_during_the_second_step)
    first = first_complaint()
    pipeline.process(first)
    pipeline.process(first)
    assert calls and rows(f"SELECT status FROM complaints WHERE id = '{first}'") == [("awaiting_approval",)]


def test_attacks_never_wait(monkeypatch) -> None:
    monkeypatch.setattr(config, "PACE", 30)
    started = monotonic()
    impersonation.run()
    assert monotonic() - started < 20


@pytest.mark.parametrize("arguments, expected", [([], 0.4), (["--pace", "0"], 0), (["--pace", "1.5"], 1.5)])
def test_serve_sets_the_pace_and_puts_it_back(monkeypatch, arguments, expected) -> None:
    from sunwai.cli import main

    seen = []
    monkeypatch.setattr(serve.uvicorn, "run", lambda app, **options: seen.append(config.PACE))
    assert main(["serve", *arguments]) == 0
    assert seen == [expected] and config.PACE == 0


def test_serve_refuses_a_negative_pace(capsys) -> None:
    from sunwai.cli import main

    with pytest.raises(SystemExit):
        main(["serve", "--pace", "-1"])
    assert "0 or more" in capsys.readouterr().err
