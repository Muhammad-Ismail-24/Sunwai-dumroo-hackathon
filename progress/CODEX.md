# Codex progress

Only Codex edits this file.

## Status
Codex Round 3 verified on Windows. The README, real-service API tests and isolated Checkpoint 2 install are complete. Two reproduced application bugs are listed under Requests.

## What works

- `sunwai/contracts.py` matches the first Python block in `docs/03_CONTRACTS.md` byte for byte.
- `config.py` holds the priority, verification, reputation, probation, discovery, review, identity, and alarm settings, plus the department table, danger words, paths, and environment defaults. Review normalization uses `REP_MAX` for the reputation scale. Use `FORGOTTEN_HOURS["unscored"]` for complaints without a score.
- All 13 SQLite tables match the contract's column lists. SQLite integrity check passed. WAL, thread-local connections, scoped database overrides, and nested write rollback are in place. Initialize each new database with `db.create_schema()` before reading its clock or events.
- Priority scoring is pure and returns a plain-English reason for each factor that earns points. Tests cover every factor, boundaries, the waiting cap, unknowns, and category independence.
- The demo clock offset belongs to the current database. Event polling returns decoded `data` and paginates by ascending ID. The offline test fixture gives each test a fresh temporary database.
- `python -m pytest -q` passed all 22 tests. `python -m sunwai.cli --help` exited successfully. The CLI tests confirm a broken module is skipped and a healthy command still runs.
- Round 1 generates 40 fictional demo complaints (30 exam, nine other complaints, and the hero) plus 12 hidden tests. The generator is pure, with a fixed demo timestamp and seeded IDs and times. The hero and its truth are side by side in `sunwai/datagen.py`.
- Both Reader styles extract facts and retry once on a mismatched evidence quote. Prioritiser uses the frozen scoring code. Resolver routes with the department table and drafts an action with Gemini or a category template. Agents consume only their task inputs and have no network imports.
- Gemini requests use `response_json_schema` and Pydantic validation, with a timeout and three total attempts on rate limits and server errors. The readable cache uses full-prompt and schema hashes with stable reader and resolver namespaces. Completed calls are persisted atomically and reused when warming in `auto` mode. Resolver warming uses the categories returned by either Reader.
- `python -m pytest tests/base tests/codex -q` passed all 44 tests with the SDK client mocked or blocked. With no API key or `.env`, `python -m sunwai.cli read "Water is leaking onto the sockets in Lab 2"` returned a 50-point urgent offline estimate with a verbatim quote.
- `show-data`, `warm-cache`, and `eval` also ran offline. Both Reader styles share the keyword fallback, which got hidden-test safety right on 12/12. The mocked interruption test verified that warming resumes without repeating completed requests.
- Round 2 adds the FastAPI routes, dashboard file serving and placeholder, and `serve` on `127.0.0.1:8000`. The serve command seeds empty databases and preserves existing demo data. The API and serve command load with independently injected fake services.
- `POST /api/run` starts one background worker. A duplicate run or reset during an active run receives 409. Stop can respond during processing. Worker crashes write a dashboard event and release the worker slot.
- Pending hidden jobs cannot expose linked events, steps, or receipts. The poll cursor holds at the first withheld event so that it and any subsequent events are delivered in order once eligible. Hidden complaints stay out of state and its counts. A finished test can be opened by ID for its visible steps and receipts without selecting the answer key.
- `python -m pytest tests/base tests/codex -q` passed all 93 tests. `python -m sunwai.cli serve --help` passed. The suite used fake services for the Round 2 routes and made no live Gemini calls.
- Round 3 adds judge-facing setup for PowerShell and macOS/Linux and real-service offline tests for reset, add, run, approval, rework, stop and resume, the alarm and all three attack routes. The tests check that attacks preserve the live demo. The state test accepts the dashboard's additive `pace` field alongside the documented fields.
- Scoped Windows result: `python -m pytest tests/base tests/codex -q` returned **101 passed, 1 xfailed**. The expected failure is the confirmed Stop → Resume race below. `serve --help` listed `--pace` before the README documented it.
- The dashboard was still being built when the clean check started. Used a read-only archive of Checkpoint 2 (`2b6c118`) in a new folder outside the working project, with a new Python 3.14.6 virtual environment, no `.env`, no copied `data/runtime` and no API key. Installed exactly `requirements.txt` from PyPI. That copy served the checkpoint's placeholder and returned HTTP 200 from `/api/state` with 40 complaints and offline mode.
- A later isolated snapshot used the same fresh virtual environment to verify the new dashboard. `serve --pace 0.75` reached the real application, which served the page and all 13 static assets and reported pace 0.75, 40 new complaints and six agents. The probe overrode only the test server's listening port because port 8000 was already in use. This was an HTTP smoke test, with dashboard actions covered by the real-service API tests.
- Ran `demo` and each attack twice in that fresh environment. Both outputs for each command matched exactly. The demo delivered 40 complaints for human approval with zero keyword-fallback readings. Impersonation blocked 4/4 and fake reviews blocked 6/6. Both attackers went from 30 to 0 and both victims stayed at 52.015. Bad work let two wrong readings through, suspended the agent at 24 (from 39), flagged zero through the safety net, and reread and repaired both.
- Repeated bad work with network random seeds 1 through 20 in the same offline copy. Twelve runs caught it before any wrong work, eight caught it after wrong work, and there were zero escapes. Ten wrong readings got through and all ten were repaired. The archived source plus the first five new end-to-end cases also passed a full `pytest -q` run (**343 passed**) with newly installed dependencies.

## Known problems

- The rules say to use the names shown, but leave some constants unnamed. Step 0 supplied names for those settings, including `DEADLINE_HOURS`, `PEOPLE_BANDS`, `TEST_REP_THRESHOLD`, and `REVIEW_WEIGHT`.
- The contracts leave `eventlog.recent()` ordering and decoded data shape open. It follows the API's oldest-first cursor order and exposes the payload as `data`. The schema table also leaves some SQL types and defaults unspecified. It uses integer row IDs for reviews and reputation events, integer flags, and nullable fields for pending results and optional links.
- The initial Step 0 workspace had no `.git` directory. The Round 3 workspace has one, and the clean check used its Checkpoint 2 commit.
- Round 1 leaves timeout and pacing values unspecified. The Gemini wrapper uses a 20-second request timeout, at least one second between requests, and one- and two-second retry waits. These transport defaults live in `llm.py` because the shared base is frozen.
- At the Codex Round 1 checkpoint, offline `eval` used estimates. It reports exact-match accuracy per field and separately checks that evidence appears verbatim. Free-form summary or quote variants can be valid even when they differ from the reference wording. Claude's later cache warming is recorded in its progress log.
- The installed Google Gen AI SDK 2.16.0 emits one Python 3.14 deprecation warning during test collection. SDK request fields were verified against the [Google Gen AI SDK docs](https://googleapis.github.io/python-genai/#json-response-schema).
- The HTTP contract defines the state and attack report shapes explicitly. For the other responses, the API returns the complaint ID as `{"id": ...}` on creation, `{"ok": true}` for control acknowledgements, `{"now": ..., "forgotten": [...]}` for clock advance, and `complaint`, `facts`, `factors`, `resolution`, `steps`, and `receipts` in complaint detail. Unscored complaints use a null `score` so zero-point complaints sort ahead of them. The dashboard should restart its polling cursor when reset clears the event sequence.

## Requests

1. **Stop can lose effect on an in-flight result when Resume is immediate.** Reproduce offline with `python -m pytest tests/codex/test_end_to_end.py -q --runxfail -k quick_resume`. The test holds a real Reader call, posts Stop then Resume, and releases the Reader. Both endpoints return 200, and the original step becomes `verified`. Expected `discarded` for the pre-stop result even if processing has been re-enabled. Likely source is `sunwai/control.py:8` and `sunwai/network/network.py:168`, where the submit check sees only the current stop flag.
2. **Fresh installs can bypass the Gemini transport retry.** With the clean environment's `google-genai 3.12.0`, the SDK defaults to `httpx2`. The verification used the actual SDK wired to `httpx2.MockTransport` that raises `httpx2.ReadTimeout("synthetic timeout")`. Calling `llm.ask_json` with a fake key produced a raw `httpx2.ReadTimeout` after one attempt, outside `LLMError`. Expected the regular retry/model fallback and an `LLMError` if all attempts fail. Likely source is `sunwai/llm.py:156`, which catches the separate `httpx.TransportError`. No network request reached Gemini. A short local reproduction from the clean venv:

   ```powershell
   & $py -c "import httpx2; from unittest.mock import MagicMock; from sunwai import llm; client=MagicMock(); client.models.generate_content.side_effect=httpx2.ReadTimeout('synthetic timeout'); llm._ask_model(client, 'gemini-3.5-flash-lite', 12, 'fixture', llm.types.GenerateContentConfig())"
   ```

The prior hidden-job audit-link request was addressed at Checkpoint 2, as recorded in Claude's progress log.

Round 1 owner checkpoint: after updating `HERO_COMPLAINT` and `HERO_TRUTH`, run `python -m sunwai.cli warm-cache` and `python -m sunwai.cli eval` with `LLM_MODE=auto` and a key. Check for 12/12 hidden-test safety for each Reader.

## AI log
| Time | Used for | What it got wrong | What changed or was rejected |
|---|---|---|---|
| 2026-12-27 23:12 PKT | Codex built the shared base and base tests. | The first CLI help showed an empty `{}` command list before any modules existed. | Create the command list after the first usable module loads. Both checkpoint commands passed again. |
| 2026-12-27 23:12 PKT | Codex checked contract fidelity, the SQLite schema, and workspace status. | The status check assumed the directory was a Git checkout. | Confirmed `.git` was absent. Used a filesystem inventory to review the files and direct checks to verify the contract and schema. |
| 2026-12-27 23:27 PKT | Codex built the Round 1 data, agents, Gemini wrapper, and CLI commands. | The first command patch tried to add and update the same file in one operation. The patch tool rejected it. | Applied a single complete add for each command module. |
| 2026-12-27 23:27 PKT | Codex reviewed validation and cache behavior after offline tests. | The initial Resolver accepted whitespace at schema validation and stripped it only after caching. | Moved whitespace stripping and the nonblank check into Pydantic validation so unusable drafts do not enter the cache. Reran both checkpoint commands successfully. |
| 2026-12-28 00:38 PKT | Codex built and tested the dashboard API. | Two fixtures embedded unescaped JSON in Python SQL strings and caused pytest collection errors. | Bound the JSON as SQLite parameters. The scoped suite then passed. |
| 2026-12-28 00:38 PKT | Codex reviewed hidden event links. | The first query treated an event with a job ID as job-linked only, which could skip a pending test referenced by its complaint ID. | Checked the complaint link independently when the supplied job references point elsewhere and added a regression case. Final result was 93 passing tests. |
| 2026-12-28 01:17 PKT | Codex exercised the README in a new Windows virtual environment. | The sandbox's first PyPI install could not resolve the host. The first local HTTP probe also used an attribute from the wrong HTTP client. | Re-ran the permitted install with network access and corrected the probe to use the standard-library response's `status`. Verified offline CLI output and the checkpoint's HTTP root and state. |
| 2026-12-28 01:17 PKT | Codex added real-service API coverage and confirmed failure cases. | The first quick-resume probe waited for the entire queue under load and timed out before inspecting the held step. | Reproduced with the scoped pytest fixture, which showed `verified` instead of `discarded`. Recorded the race and the separate SDK timeout issue without editing application files. |
