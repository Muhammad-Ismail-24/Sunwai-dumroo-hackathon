# Claude Code round 3: Dashboard

**Read:** all of `06_UI.md`, HTTP API in `03_CONTRACTS.md`, demo script in `07_SUBMISSION.md`. **Needs:** Checkpoint 2, so the real API is running. **By:** Mon 3:30 PM.

**Codex is writing `README.md` and end-to-end tests at this moment.** If it reports a bug in your files, the owner will pass it to you; that comes before polish.

## Build, in this order so there is always something to show
1. Layout, top bar, stop button, polling
2. Complaint queue and selected complaint, with score factors and highlighted evidence
3. Trust receipt, approve and return
4. Agents panel with reputation bars and pause
5. Activity feed and attack lab
6. Polish: empty and error states, keyboard focus, narrow screens

Do not edit `api.py`. If a field is truly missing, write it under Requests and tell the owner.

## Watch for
- Polling that resets the scroll position, the selected complaint or a half-filled form
- Complaint text placed with `innerHTML`
- The attack lab hiding what got through

## Done when
- The whole demo script in `07_SUBMISSION.md` can be done from the page, with no terminal
- STOP visibly halts a run within one step
- It works with the internet off, and there are no browser console errors
- `python -m pytest tests/base tests/claude -q` still passes
