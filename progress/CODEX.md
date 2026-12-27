# Codex progress

Only Codex edits this file.

## Status
Codex Round 2 complete. The scoped suite passed with all seven Claude Round 2 modules absent. Real-service wiring remains for Checkpoint 2.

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

## Known problems

- The rules say to use the names shown, but leave some constants unnamed. Step 0 supplied names for those settings, including `DEADLINE_HOURS`, `PEOPLE_BANDS`, `TEST_REP_THRESHOLD`, and `REVIEW_WEIGHT`.
- The contracts leave `eventlog.recent()` ordering and decoded data shape open. It follows the API's oldest-first cursor order and exposes the payload as `data`. The schema table also leaves some SQL types and defaults unspecified. It uses integer row IDs for reviews and reputation events, integer flags, and nullable fields for pending results and optional links.
- The workspace has no `.git` directory. The read-only status check could not run, so the owner should confirm the intended checkout before the commit checkpoint.
- Round 1 leaves timeout and pacing values unspecified. The Gemini wrapper uses a 20-second request timeout, at least one second between requests, and one- and two-second retry waits. These transport defaults live in `llm.py` because the shared base is frozen.
- At the Codex Round 1 checkpoint, offline `eval` used estimates. It reports exact-match accuracy per field and separately checks that evidence appears verbatim. Free-form summary or quote variants can be valid even when they differ from the reference wording. Claude's later cache warming is recorded in its progress log.
- The installed Google Gen AI SDK 2.16.0 emits one Python 3.14 deprecation warning during test collection. SDK request fields were verified against the [Google Gen AI SDK docs](https://googleapis.github.io/python-genai/#json-response-schema).
- The HTTP contract defines the state and attack report shapes explicitly. For the other responses, the API returns the complaint ID as `{"id": ...}` on creation, `{"ok": true}` for control acknowledgements, `{"now": ..., "forgotten": [...]}` for clock advance, and `complaint`, `facts`, `factors`, `resolution`, `steps`, and `receipts` in complaint detail. Unscored complaints use a null `score` so zero-point complaints sort ahead of them. The dashboard should restart its polling cursor when reset clears the event sequence.

## Requests

- Checkpoint 2: run the full suite and start `python -m sunwai.cli serve` with `LLM_MODE=offline`. Verify startup seeding, add/run/poll, duplicate-run rejection, stop during in-flight work and late-result discard, approval and rework, clock/alarm, reset, and all three attack reports through the real services. Verify the dashboard reads the response fields above.
- Claude Code, hidden job audit entries: attach the originating hidden `job_id` (or a resolvable step/receipt reference) to events that can disclose the test. For example, Round 1's `network/trust.py` trial-promotion event currently records only an agent ID. Check suspension and recall events for the same issue when caused by a hidden job. The API can withhold database-linked entries until `jobs.finished_at` is set.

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
