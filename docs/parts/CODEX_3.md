# Codex round 3: README and full testing

**Read:** `01_BRIEF.md`, `05_ATTACKS.md`, `07_SUBMISSION.md`. **Needs:** Checkpoint 2. **By:** Mon 3:30 PM.

**Claude Code is building `sunwai/web/` at this moment.** Do not edit it or judge its half-finished state.

## Build
1. `README.md` for a judge with 5 minutes and no API key:
   - What it is, in 3 sentences
   - Setup for Windows PowerShell and for macOS or Linux
   - How to run the demo, the dashboard and each attack, with what to expect
   - Optional live Gemini setup, a small folder map, how to run tests, known limits
2. `tests/codex/test_end_to_end.py`: with real services and offline mode, run everything through the API: reset, run, approve, return, stop and resume, all three attacks, advance the clock.
3. **Fresh copy test:** copy the project to a new temporary folder outside this one, without `.env` or `data/runtime`, make a new virtual environment, and follow the README exactly.
4. Run `demo` and each attack twice and confirm the results are the same.
5. Review **your own** files for dead code, unclear names and secrets.

## Bugs you find in Claude Code's files
Do not fix them. Write them under Requests in `progress/CODEX.md`: the command, what happened, what should happen, and the likely line.

## Done when
The fresh copy works from the README alone, `python -m pytest tests/base tests/codex -q` passes, and the attack numbers in the README come from a real run.
