# Sunwai

Sunwai is a trust network where AI agents owned by different organisations work together on fictional university complaints. A Reader extracts facts, a Prioritiser scores the complaint by seriousness using fixed rules, and a Resolver drafts an action for a human to approve. Signed messages, trust receipts, and an event log show who did the work, why they were chosen, and how they earned or lost reputation.

## Run offline in five minutes

Use Python 3.11 or newer. Open PowerShell in the project folder. The first setup downloads Python dependencies. The demo itself needs no API key.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
$env:LLM_MODE = "offline"

& $py -m sunwai.cli demo
& $py -m sunwai.cli attack impersonation
& $py -m sunwai.cli attack fake-reviews
& $py -m sunwai.cli attack bad-work
& $py -m sunwai.cli serve
```

On macOS or Linux, run these commands from the project folder.

```sh
python3 -m venv .venv
py="./.venv/bin/python"
"$py" -m pip install -r requirements.txt
export LLM_MODE=offline

"$py" -m sunwai.cli demo
"$py" -m sunwai.cli attack impersonation
"$py" -m sunwai.cli attack fake-reviews
"$py" -m sunwai.cli attack bad-work
"$py" -m sunwai.cli serve
```

Open [the local dashboard](http://127.0.0.1:8000/). If you ran the terminal demo first, reset the dashboard to see the unprocessed queue. Process the complaints, open one to inspect its score factors and trust receipts, then approve or return its draft. Use **Stop** during processing. Once processing is idle, use **Resume** and process the queue again. Advance the demo clock to see which complaints have waited too long. Press `Ctrl+C` in the terminal to stop the server.

To slow the dashboard down while presenting, start it with `& $py -m sunwai.cli serve --pace 0.75` in PowerShell or `"$py" -m sunwai.cli serve --pace 0.75` on macOS or Linux. The value is the wait in seconds before each step.

The terminal demo starts fresh, processes 40 complaints and prints the top scores, a trust receipt, and final agent reputations. The dashboard runs on your own machine. The attack commands use separate temporary databases so the demo queue stays intact.

## What to expect from the attacks

Each report shows what was tried, how the network responded, and what happened to reputation.

| Command suffix | Offline result at the default seed |
| --- | --- |
| `attack impersonation` | 4 of 4 blocked. ShadowDesk was suspended and fell from 30 to 0. RouteRight stayed at 52.015. |
| `attack fake-reviews` | 6 of 6 blocked. All six rogue accounts were suspended. StarBoost fell from 30 to 0 and HelpDesk stayed at 52.015. |
| `attack bad-work` | Two wrong readings got through. A failed hidden test dropped SpeedySolve from 39 to 24 and triggered suspension. Both complaints were reread and corrected after recall. The safety net flagged zero in this run. |

## Limits

- A real quote proves the Reader quoted the complaint. It can still misread the facts. In 20 additional seeded trials, the bad-work agent was caught in all 20, but 10 wrong readings got through before recall. Twenty runs do not prove it will always be caught. The agent handled no dangerous complaints in those trials, so they did not test the safety net.
- Agents run inside one process. Owners are approved by a human. A stolen key can impersonate its holder, and approved owners who cooperate can influence reviews within the review cap.
- The Resolver’s department is checked by code. A human still needs to judge the proposed action. Uncached offline complaints use a simple keyword estimate that can miss risks.

## Optional Gemini setup

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` there. In the same PowerShell session as above, switch to auto mode, warm the cache if needed, and evaluate both readers.

```powershell
$env:LLM_MODE = "auto"
& $py -m sunwai.cli warm-cache
& $py -m sunwai.cli eval
& $py -m sunwai.cli serve
```

Auto mode uses saved answers first. Gemini extracts facts and drafts actions. Python calculates priority and applies the trust rules.

## Files and tests

| Path | What to look for |
| --- | --- |
| `sunwai/network/` | Signed messages, discovery, verification and reputation |
| `sunwai/pipeline.py` and `sunwai/agents/` | Complaint workflow and the three agent roles |
| `sunwai/api.py` and `sunwai/web/` | Dashboard API and browser interface |
| `data/llm_cache.json` | Bundled responses for the offline demo |
| `tests/` | Base, network and end-to-end tests |

Run the tests in the offline PowerShell environment.

```powershell
& $py -m pytest -q
```
