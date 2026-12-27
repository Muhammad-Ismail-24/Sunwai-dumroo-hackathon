# Codex round 2: API

**Read:** HTTP API, function signatures and tables in `03_CONTRACTS.md`; threads and stopping in `02_ARCHITECTURE.md`. **Needs:** Checkpoint 1. **By:** Mon 12:30 PM.

**Claude Code is writing `pipeline.py`, `control.py`, `alarm.py`, `seed.py` and `attacks/` at this moment.** Do not wait for them, create them or edit them.

## Build
1. `services.py`: a `Services` dataclass holding the functions the API calls (reset, add complaint, process all, stop, resume, is stopped, pause, unpause, approve, return, check forgotten, and the three attacks). `real_services()` imports the real modules **inside the function**, so the file loads before they exist. Signatures are in the contracts.
2. `api.py`: `create_app(services: Services | None = None)`.
   - Every route in the contracts. Keep routes thin
   - `/api/state` and the complaint detail read the database tables directly; the schema is fixed
   - `/api/run` starts one background thread, returns 409 if already running, and records an event if the run crashes
   - Unknown ids return 404. Empty complaints, or ones over 2,000 characters, return 422
   - Hidden tests never appear in state, counts or events that are still in progress
   - Serve `sunwai/web/` at `/`, with a plain placeholder response if the folder has no page yet
3. `commands/serve.py`: runs on `127.0.0.1:8000` and seeds the data if the database is empty.

## Tests, in `tests/codex/`
Use `TestClient` with **fake services** and rows you insert yourself: state shape and sort order, hidden tests stay hidden, add a complaint, run and 409, stop and resume, approve and return, each attack route, 404 and 422.

## Done when
`python -m pytest tests/base tests/codex -q` passes without any of Claude Code's round 2 files. The real connection is tested at Checkpoint 2.
