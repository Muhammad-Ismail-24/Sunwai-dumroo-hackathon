# Step 0: Shared base (Codex, alone)

Both agents build on this, so it must be right. **Claude Code waits until it is done.** After this step these files are frozen.

**Read:** all of `03_CONTRACTS.md`, all of `04_RULES.md`, files and threads in `02_ARCHITECTURE.md`. **By:** Mon 12:00 AM.

## Build
1. Project files:
   - `requirements.txt`: fastapi, uvicorn, pydantic>=2, pynacl, google-genai, python-dotenv, pytest, httpx
   - `.gitignore`: `.env`, `.venv/`, `data/runtime/`, `__pycache__/`, `.pytest_cache/`
   - `.env.example`: `GEMINI_API_KEY=`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `LLM_MODE=auto`
2. `contracts.py`: copy the block from `03_CONTRACTS.md` unchanged.
3. `config.py`: **every** named number in `04_RULES.md`, including trust, discovery, reviews, identity and alarm, since nobody can add them later. Also the department table, a good `DANGER_WORDS` list, `SEED = 42`, `MAX_RETRIES = 2`, paths and env settings.
4. `db.py`: every table in the contracts, WAL mode, one connection per thread, write lock, `use_database()`.
5. `clock.py`, `eventlog.py`.
6. `priority.py`: `score()` as a pure function. Every factor has a plain reason, such as "Deadline in 24 hours". List only factors with points.
7. `cli.py`: run as `python -m sunwai.cli`. It imports every module in `sunwai/commands/` with `pkgutil` and calls `add_commands`. If one module fails to import, print a warning and carry on, so one agent's unfinished file cannot break the other's commands.
8. Empty `__init__.py` in `sunwai/`, `sunwai/agents/`, `sunwai/network/`, `sunwai/attacks/` and `sunwai/commands/`, so neither agent has to create them.
9. `tests/conftest.py`: a fixture giving each test a fresh temporary database and `LLM_MODE=offline`. Use unique test file names across folders.

## Tests, in `tests/base/`
Each priority factor alone, the 48-hour edge, all people bands, the waiting cap, unknown values, and **the same facts under every category give the same score**. Two databases stay separate, including across threads. The clock offset works. A broken command file does not break the CLI.

## Done when
`python -m pytest -q` passes, and `python -m sunwai.cli --help` runs.
