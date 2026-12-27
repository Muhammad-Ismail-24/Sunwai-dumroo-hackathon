# Claude Code round 3: Dashboard

**Read:** all of `06_UI.md`, HTTP API in `03_CONTRACTS.md`, demo script in `07_SUBMISSION.md`. **Needs:** Checkpoint 2, so the real API is running. **By:** Mon 3:30 PM.

**Codex is writing `README.md` and end-to-end tests at this moment.** If it reports a bug in your files, the owner will pass it to you; that comes before polish.

## Build, in this order so there is always something to show
1. The `--pace` setting, with tests: `serve.py`, `config.py`, `pipeline.py`
2. Page frame, top bar, STOP, polling, one shared state store
3. Live network map: stations, agents, rings, moving slips
4. Discovery lines, stamps, reputation changes, suspension, stop and resume on the map
5. Queue with sliding rows, and the case file with the stacked score bar and trust receipt
6. Attack lab with replay
7. Activity drawer, states, keyboard, reduced motion, narrow screens

Split the code into small files under `sunwai/web/`, such as `api.js`, `store.js`, `map.js`, `queue.js`, `casefile.js` and `attacks.js`, as plain ES modules. The owner must be able to explain them.

Do not edit `api.py`. If a field is truly missing, write it under Requests and tell the owner.

## Watch for
- Polling that resets the scroll position, the selected complaint or a half-filled form
- Complaint text placed with `innerHTML`
- The attack lab hiding what got through
- The map falling behind the real state, or showing movement that did not happen
- Slips or lines left behind after a reset

## Done when
- The whole demo script in `07_SUBMISSION.md` can be done from the page, with no terminal
- STOP visibly halts a run within one step, at the default pace
- It works with the internet off, and there are no browser console errors
- `python -m pytest tests/base tests/claude -q` still passes
