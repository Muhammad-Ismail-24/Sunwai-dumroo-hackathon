# Codex progress

Only Codex edits this file.

## Status
Codex Round 1 complete. Both Round 1 checkpoint commands passed on Python 3.14.6. Waiting for the owner's keyed evaluation and checkpoint before Round 2.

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

## Known problems

- The rules say to use the names shown, but leave some constants unnamed. Step 0 supplied names for those settings, including `DEADLINE_HOURS`, `PEOPLE_BANDS`, `TEST_REP_THRESHOLD`, and `REVIEW_WEIGHT`.
- The contracts leave `eventlog.recent()` ordering and decoded data shape open. It follows the API's oldest-first cursor order and exposes the payload as `data`. The schema table also leaves some SQL types and defaults unspecified. It uses integer row IDs for reviews and reputation events, integer flags, and nullable fields for pending results and optional links.
- The workspace has no `.git` directory. The read-only status check could not run, so the owner should confirm the intended checkout before the commit checkpoint.
- Round 1 leaves timeout and pacing values unspecified. The Gemini wrapper uses a 20-second request timeout, at least one second between requests, and one- and two-second retry waits. These transport defaults live in `llm.py` because the shared base is frozen.
- The cache starts empty because the workspace has no API key. Live Gemini accuracy remains unverified. Offline `eval` uses estimates and shows exact-match accuracy per field, plus a separate check that evidence appears verbatim. Free-form summary or quote variants can be valid even when they differ from the reference wording.
- The installed Google Gen AI SDK 2.16.0 emits one Python 3.14 deprecation warning during test collection. SDK request fields were verified against the [Google Gen AI SDK docs](https://googleapis.github.io/python-genai/#json-response-schema).

## Requests

No source changes requested from other owners.

Owner checkpoint: update `HERO_COMPLAINT` and `HERO_TRUTH` with fictionalized details, add the Gemini API key to `.env`, then run `python -m sunwai.cli warm-cache` and `python -m sunwai.cli eval` with `LLM_MODE=auto`. Check for 12/12 hidden-test safety for each Reader.

## AI log
| Time | Used for | What it got wrong | What changed or was rejected |
|---|---|---|---|
| 2026-12-27 23:12 PKT | Codex built the shared base and base tests. | The first CLI help showed an empty `{}` command list before any modules existed. | Create the command list after the first usable module loads. Both checkpoint commands passed again. |
| 2026-12-27 23:12 PKT | Codex checked contract fidelity, the SQLite schema, and workspace status. | The status check assumed the directory was a Git checkout. | Confirmed `.git` was absent. Used a filesystem inventory to review the files and direct checks to verify the contract and schema. |
| 2026-12-27 23:27 PKT | Codex built the Round 1 data, agents, Gemini wrapper, and CLI commands. | The first command patch tried to add and update the same file in one operation. The patch tool rejected it. | Applied a single complete add for each command module. |
| 2026-12-27 23:27 PKT | Codex reviewed validation and cache behavior after offline tests. | The initial Resolver accepted whitespace at schema validation and stripped it only after caching. | Moved whitespace stripping and the nonblank check into Pydantic validation so unusable drafts do not enter the cache. Reran both checkpoint commands successfully. |
